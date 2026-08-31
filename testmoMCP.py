# cspell:ignore TESTMO testmo
import os
import re
import httpx
from fastmcp import FastMCP
from typing import Optional, List, Dict, Any
import json

# Initialize the MCP Server
mcp = FastMCP("Testmo MCP")

# Configuration
# Users should set these environment variables or pass them when running
TESTMO_BASE_URL = os.getenv("TESTMO_BASE_URL")  # e.g., "https://mycompany.testmo.net"
TESTMO_TOKEN = os.getenv("TESTMO_TOKEN")
# Optional default for instances where Expiration Date is a required custom field.
TESTMO_DEFAULT_EXPIRATION_DATE = os.getenv("TESTMO_DEFAULT_EXPIRATION_DATE")

if not TESTMO_BASE_URL or not TESTMO_TOKEN:
    print("Warning: TESTMO_BASE_URL or TESTMO_TOKEN environment variables are not set.")
    print("Please set them before running or ensure the AI client provides them.")

def get_headers() -> Dict[str, str]:
    """Helper to construct auth headers."""
    if not TESTMO_TOKEN:
        raise ValueError("TESTMO_TOKEN environment variable is missing.")
    return {
        "Authorization": f"Bearer {TESTMO_TOKEN}",
        "Content-Type": "application/json",
        "Accept": "application/json"
    }

def clean_url(url: str) -> str:
    """Ensure URL ends with /api/v1 for the base."""
    url = url.strip().rstrip("/")
    if not url.endswith("/api/v1"):
        url = f"{url}/api/v1"
    return url

@mcp.tool()
async def list_projects() -> str:
    """
    List all projects in Testmo to get their IDs.
    Use this to find the 'project_id' needed for other tools.
    """
    if not TESTMO_BASE_URL:
        return "Error: TESTMO_BASE_URL is not configured."

    url = f"{clean_url(TESTMO_BASE_URL)}/projects"
    
    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(url, headers=get_headers())
            response.raise_for_status()
            data = response.json()
            
            # Format output for easier AI reading
            projects = data.get("result", [])
            output = ["Found Projects:"]
            for p in projects:
                output.append(f"ID: {p['id']} | Name: {p['name']} | Active: {not p.get('is_completed')}")
            return "\n".join(output)
        except httpx.HTTPStatusError as e:
            return f"API Error: {e.response.status_code} - {e.response.text}"
        except Exception as e:
            return f"Error: {str(e)}"


@mcp.tool()
async def get_project_templates(project_id: int) -> str:
    """
    Get templates available for a project. This is essential for creating test cases with steps.
    The 'Case (steps)' template allows step-by-step test cases with expected results.
    Returns template IDs needed for create_test_case.
    """
    if not TESTMO_BASE_URL:
        return "Error: TESTMO_BASE_URL is not configured."

    # Get cases with expands to retrieve templates
    url = f"{clean_url(TESTMO_BASE_URL)}/projects/{project_id}/cases?expands=templates&limit=1"
    
    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(url, headers=get_headers())
            response.raise_for_status()
            data = response.json()
            
            templates = data.get("expands", {}).get("templates", [])
            if not templates:
                return "No templates found. Check if the project exists and has templates configured."
            
            output = [f"Templates for Project {project_id}:"]
            output.append("-" * 50)
            for t in templates:
                default_str = " (DEFAULT)" if t.get('is_default') else ""
                output.append(f"ID: {t['id']} | Name: {t['name']}{default_str}")
            output.append("-" * 50)
            output.append("\nNOTE: For test cases with steps, use the 'Case (steps)' template.")
            output.append("Pass the template_id when creating test cases to use steps.")
            return "\n".join(output)
        except httpx.HTTPStatusError as e:
            return f"API Error: {e.response.status_code} - {e.response.text}"
        except Exception as e:
            return f"Error: {str(e)}"


@mcp.tool()
async def get_project_folders(project_id: int) -> str:
    """
    List folders (repositories) within a project to verify where to place a test case.
    Returns ID and Name of folders.
    """
    if not TESTMO_BASE_URL:
        return "Error: TESTMO_BASE_URL is not configured."

    # Note: Testmo often treats 'folders' as the organization structure for cases
    url = f"{clean_url(TESTMO_BASE_URL)}/projects/{project_id}/folders"
    
    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(url, headers=get_headers())
            response.raise_for_status()
            data = response.json()
            
            folders = data.get("result", [])
            if not folders:
                return "No folders found in this project."
                
            output = [f"Folders for Project {project_id}:"]
            for f in folders:
                output.append(f"ID: {f['id']} | Name: {f['name']} | Parent ID: {f.get('parent_id')}")
            return "\n".join(output)
        except Exception as e:
            return f"Error fetching folders: {str(e)}"


@mcp.tool()
async def create_folder(
    project_id: int,
    name: str,
    parent_id: Optional[int] = None
) -> str:
    """
    Create a new folder in a Testmo project to organize test cases.
    
    Args:
        project_id: The ID of the project.
        name: The name of the folder to create.
        parent_id: Optional parent folder ID (for nested folders).
    
    Returns:
        The created folder's ID and name.
    """
    if not TESTMO_BASE_URL:
        return "Error: TESTMO_BASE_URL is not configured."

    url = f"{clean_url(TESTMO_BASE_URL)}/projects/{project_id}/folders"
    
    folder_data = {"name": name}
    if parent_id:
        folder_data["parent_id"] = parent_id
    
    # Testmo API expects folders wrapped in a "folders" array
    request_body = {"folders": [folder_data]}

    async with httpx.AsyncClient() as client:
        try:
            response = await client.post(url, json=request_body, headers=get_headers())
            response.raise_for_status()
            results = response.json().get("result", [])
            if results and len(results) > 0:
                result = results[0]
                return f"Success! Folder Created.\nID: {result.get('id')}\nName: {result.get('name')}"
            return "Folder created but no result returned."
        except httpx.HTTPStatusError as e:
            return f"Failed to create folder: {e.response.text}"
        except Exception as e:
            return f"Error: {str(e)}"


def parse_steps_to_testmo_format(steps_text: str) -> List[Dict[str, str]]:
    """
    Parse steps text into Testmo's required format.
    
    Testmo expects steps in this EXACT format:
    [
        {"text1": "<p>step content</p>", "text3": "<p>expected result</p>"},
        ...
    ]
    
    Where:
    - text1 = step description (wrapped in <p> tags)
    - text3 = expected result (wrapped in <p> tags)
    
    Accepts various input formats:
    1. Numbered steps with | separator:
       "1. Do something | Expected: Something happens"
    2. Numbered steps with expected on next line:
       "1. Do something
        Expected: Something happens"
    3. Simple numbered list:
       "1. Do something
        2. Do another thing"
    """
    steps_list = []
    lines = steps_text.strip().split('\n')
    
    current_step = None
    step_content = ""
    step_expected = ""
    
    for line in lines:
        line = line.strip()
        if not line:
            continue
            
        # Check if this is a new step (starts with number)
        step_match = re.match(r'^[\d]+[.\)]\s*(.+)', line)
        
        if step_match:
            # Save previous step if exists
            if current_step is not None:
                # Testmo format: text1 for step, text3 for expected, wrapped in <p> tags
                step_obj = {
                    "text1": f"<p>{step_content}</p>",
                    "text3": f"<p>{step_expected}</p>" if step_expected else "<p></p>"
                }
                steps_list.append(step_obj)
            
            step_content = step_match.group(1).strip()
            step_expected = ""
            current_step = True
            
            # Check if there's an expected result in the same line (| separator)
            if ' | Expected:' in step_content:
                parts = step_content.split(' | Expected:', 1)
                step_content = parts[0].strip()
                step_expected = parts[1].strip() if len(parts) > 1 else ""
            elif ' | ' in step_content:
                parts = step_content.split(' | ', 1)
                step_content = parts[0].strip()
                step_expected = parts[1].strip() if len(parts) > 1 else ""
        elif current_step is not None:
            # This might be an expected result on a separate line
            if line.lower().startswith('expected:'):
                step_expected = line[9:].strip()
            elif line.lower().startswith('expected result:'):
                step_expected = line[16:].strip()
            else:
                # Append to content if it's a continuation
                step_content += " " + line
    
    # Don't forget the last step
    if current_step is not None:
        step_obj = {
            "text1": f"<p>{step_content}</p>",
            "text3": f"<p>{step_expected}</p>" if step_expected else "<p></p>"
        }
        steps_list.append(step_obj)
    
    return steps_list


def _format_steps_from_json_list(steps: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    formatted_steps: List[Dict[str, str]] = []
    for step in steps:
        if "text1" in step:
            formatted_steps.append({
                "text1": step.get("text1") or "<p></p>",
                "text3": step.get("text3") or "<p></p>"
            })
            continue

        content = step.get("content", step.get("step", step.get("description", "")))
        expected = step.get("expected", step.get("expected_result", step.get("result", "")))
        formatted_steps.append({
            "text1": f"<p>{content}</p>",
            "text3": f"<p>{expected}</p>" if expected else "<p></p>"
        })
    return formatted_steps


def _resolve_expiration_date(custom_expiration_date: Optional[str] = None) -> Optional[str]:
    if custom_expiration_date is not None:
        return custom_expiration_date
    return TESTMO_DEFAULT_EXPIRATION_DATE or None


def _build_create_test_case_payload(
    title: str,
    description: Optional[str] = None,
    steps: Optional[str] = None,
    expected_result: Optional[str] = None,
    folder_id: Optional[int] = None,
    priority_id: Optional[int] = None,
    template_id: Optional[int] = None,
    estimate: Optional[int] = None,
    custom_expiration_date: Optional[str] = None
) -> Dict[str, Any]:
    payload: Dict[str, Any] = {"name": title}

    if folder_id:
        payload["folder_id"] = folder_id
    if template_id:
        payload["template_id"] = template_id
    if estimate:
        payload["estimate"] = estimate
    if priority_id:
        payload["custom_priority"] = priority_id
    if description:
        payload["custom_description"] = description

    expiration_date = _resolve_expiration_date(custom_expiration_date)
    if expiration_date:
        payload["custom_expiration_date"] = expiration_date

    if steps:
        parsed_steps = parse_steps_to_testmo_format(steps)
        if expected_result and parsed_steps:
            last_step = parsed_steps[-1]
            if last_step.get("text3") == "<p></p>":
                last_step["text3"] = f"<p>{expected_result}</p>"
        payload["custom_steps"] = parsed_steps
    elif expected_result:
        if description:
            payload["custom_description"] = f"{description}\n\nExpected Result: {expected_result}"
        else:
            payload["custom_description"] = f"Expected Result: {expected_result}"

    return payload


def _build_update_test_case_payload(
    case_id: int,
    name: Optional[str] = None,
    folder_id: Optional[int] = None,
    state_id: Optional[int] = None,
    estimate: Optional[int] = None,
    custom_expiration_date: Optional[str] = None,
    description: Optional[str] = None,
    steps: Optional[str] = None,
    steps_json: Optional[str] = None,
    priority_id: Optional[int] = None
) -> Dict[str, Any]:
    payload: Dict[str, Any] = {"ids": [case_id]}

    if name:
        payload["name"] = name
    if folder_id is not None:
        payload["folder_id"] = folder_id
    if state_id is not None:
        payload["state_id"] = state_id
    if estimate is not None:
        payload["estimate"] = estimate
    if custom_expiration_date is not None:
        payload["custom_expiration_date"] = custom_expiration_date
    elif TESTMO_DEFAULT_EXPIRATION_DATE:
        payload["custom_expiration_date"] = TESTMO_DEFAULT_EXPIRATION_DATE
    if description is not None:
        payload["custom_description"] = description
    if priority_id is not None:
        payload["custom_priority"] = priority_id

    if steps_json:
        parsed = json.loads(steps_json)
        payload["custom_steps"] = _format_steps_from_json_list(parsed)
    elif steps:
        payload["custom_steps"] = parse_steps_to_testmo_format(steps)

    return payload


def _status_lookup_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.strip().lower())


def _match_status_id(statuses: List[Dict[str, Any]], status: str) -> Optional[int]:
    if status.isdigit():
        return int(status)

    wanted = _status_lookup_key(status)
    aliases = {
        "pass": "passed",
        "ok": "passed",
        "fail": "failed",
        "blocked": "blocked",
        "untested": "untested",
        "retest": "retest",
        "skipped": "skipped"
    }
    wanted = aliases.get(wanted, wanted)

    for item in statuses:
        names = [
            str(item.get("system_name") or ""),
            str(item.get("name") or "")
        ]
        names.extend(str(alias) for alias in (item.get("aliases") or []))
        if any(_status_lookup_key(name) == wanted for name in names if name):
            return item.get("id")
    return None


def _extract_run_id(result: Any) -> Optional[int]:
    if isinstance(result, dict):
        if result.get("id"):
            return result.get("id")
        nested = result.get("result")
        if isinstance(nested, dict):
            return nested.get("id")
        if isinstance(nested, list) and nested:
            first = nested[0]
            if isinstance(first, dict):
                return first.get("id")
    return None


@mcp.tool()
async def create_test_case(
    project_id: int, 
    title: str, 
    description: str, 
    steps: Optional[str] = None,
    expected_result: Optional[str] = None,
    folder_id: Optional[int] = None,
    priority_id: Optional[int] = None,
    template_id: Optional[int] = None,
    estimate: Optional[int] = None,
    custom_expiration_date: Optional[str] = None
) -> str:
    """
    Create a new Test Case in Testmo with proper steps formatting.
    
    Args:
        project_id: The ID of the project (use list_projects to find this).
        title: The name/summary of the test case.
        description: Preconditions or general description of the test.
        steps: Test steps as numbered list. Format each step as:
               "1. Step description | Expected: expected result"
               Or just "1. Step description" without expected result per step.
        expected_result: Overall expected outcome.
        folder_id: Optional ID of the folder to place the case in.
        priority_id: Optional priority ID (1=Low, 2=Medium, 3=High, 4=Critical).
        template_id: Optional template ID. Use get_project_templates to find the 'Case (steps)' template ID.
        estimate: Optional estimated execution time in minutes (e.g., 60 for 1 hour, 480 for 8 hours).
        custom_expiration_date: Expiration date in YYYY-MM-DD format. Include this
            when Expiration Date is a required Testmo custom field. Falls back to
            TESTMO_DEFAULT_EXPIRATION_DATE when set.
    
    Example steps format:
        "1. Navigate to login page | Expected: Login page loads
         2. Enter valid credentials | Expected: Fields accept input  
         3. Click Login button | Expected: User is logged in"
    """
    if not TESTMO_BASE_URL:
        return "Error: TESTMO_BASE_URL is not configured."

    url = f"{clean_url(TESTMO_BASE_URL)}/projects/{project_id}/cases"
    payload = _build_create_test_case_payload(
        title=title,
        description=description,
        steps=steps,
        expected_result=expected_result,
        folder_id=folder_id,
        priority_id=priority_id,
        template_id=template_id,
        estimate=estimate,
        custom_expiration_date=custom_expiration_date
    )
    request_body = {"cases": [payload]}

    async with httpx.AsyncClient() as client:
        try:
            response = await client.post(url, json=request_body, headers=get_headers())
            response.raise_for_status()
            results = response.json().get("result", [])
            if results and len(results) > 0:
                result = results[0]
                case_id = result.get('id')
                return f"Success! Test Case Created.\nID: {case_id}\nName: {result.get('name')}\nLink: {TESTMO_BASE_URL}/cases/view/{case_id}"
            return "Test case created but no result returned."
        except httpx.HTTPStatusError as e:
            error_msg = f"Failed to create test case: {e.response.text}"
            # Add debug info
            error_msg += f"\n\nDebug - Request payload sent:\n{json.dumps(request_body, indent=2)}"
            return error_msg
        except Exception as e:
            return f"Error: {str(e)}"


@mcp.tool()
async def create_test_case_with_steps_json(
    project_id: int,
    title: str,
    steps_json: str,
    description: Optional[str] = None,
    folder_id: Optional[int] = None,
    priority_id: Optional[int] = None,
    template_id: Optional[int] = None,
    estimate: Optional[int] = None,
    custom_expiration_date: Optional[str] = None
) -> str:
    """
    Create a test case with steps provided as JSON array for more control.
    Use this when you need precise control over step formatting.
    
    Args:
        project_id: The ID of the project.
        title: The name/summary of the test case.
        steps_json: JSON array of steps in Testmo format. Each step needs 'text1' (step) and 'text3' (expected).
                   Example: '[{"text1": "<p>Click login</p>", "text3": "<p>Page loads</p>"}]'
                   Or simpler: '[{"content": "Click login", "expected": "Page loads"}]' (will be converted)
        description: Optional description/preconditions.
        folder_id: Optional folder ID.
        priority_id: Optional priority (1=Low, 2=Medium, 3=High, 4=Critical).
        template_id: Template ID (use get_project_templates to find 'Case (steps)' template).
        estimate: Estimated time in minutes (e.g., 60 for 1 hour, 480 for 8 hours/1 day).
        custom_expiration_date: Expiration date in YYYY-MM-DD format. Falls back to
            TESTMO_DEFAULT_EXPIRATION_DATE when set.
    """
    if not TESTMO_BASE_URL:
        return "Error: TESTMO_BASE_URL is not configured."

    try:
        steps = json.loads(steps_json)
    except json.JSONDecodeError as e:
        return f"Invalid JSON for steps: {str(e)}"

    formatted_steps = _format_steps_from_json_list(steps)

    url = f"{clean_url(TESTMO_BASE_URL)}/projects/{project_id}/cases"
    
    payload = {
        "name": title,
        "custom_steps": formatted_steps
    }
    
    if folder_id:
        payload["folder_id"] = folder_id
    if template_id:
        payload["template_id"] = template_id
    if estimate:
        payload["estimate"] = estimate
    if priority_id:
        payload["custom_priority"] = priority_id
    if description:
        payload["custom_description"] = description
    expiration_date = _resolve_expiration_date(custom_expiration_date)
    if expiration_date:
        payload["custom_expiration_date"] = expiration_date
    
    request_body = {"cases": [payload]}

    async with httpx.AsyncClient() as client:
        try:
            response = await client.post(url, json=request_body, headers=get_headers())
            response.raise_for_status()
            results = response.json().get("result", [])
            if results and len(results) > 0:
                result = results[0]
                case_id = result.get('id')
                return f"Success! Test Case Created.\nID: {case_id}\nName: {result.get('name')}\nLink: {TESTMO_BASE_URL}/cases/view/{case_id}"
            return "Test case created but no result returned."
        except httpx.HTTPStatusError as e:
            error_msg = f"Failed to create test case: {e.response.text}"
            error_msg += f"\n\nDebug - Request payload sent:\n{json.dumps(request_body, indent=2)}"
            return error_msg
        except Exception as e:
            return f"Error: {str(e)}"


def _format_test_case_details(case_id: int, case: Dict[str, Any]) -> str:
    output = [f"Test Case Details (ID: {case_id}):"]
    output.append("-" * 50)
    output.append(f"Name: {case.get('name')}")
    output.append(f"Template ID: {case.get('template_id')}")
    output.append(f"Folder ID: {case.get('folder_id')}")
    output.append(f"State ID: {case.get('state_id')}")

    est = case.get('estimate')
    if est:
        hours = est // 60
        mins = est % 60
        if hours > 0 and mins > 0:
            est_str = f"{hours}h {mins}m"
        elif hours > 0:
            est_str = f"{hours}h"
        else:
            est_str = f"{mins}m"
        output.append(f"Estimate: {est_str} ({est} minutes)")
    else:
        output.append("Estimate: Not set")

    output.append(f"Created: {case.get('created_at')}")
    output.append(f"Updated: {case.get('updated_at')}")

    custom_fields = []
    for key, value in case.items():
        if key.startswith('custom_'):
            custom_fields.append(f"  {key}: {value}")

    if custom_fields:
        output.append("-" * 50)
        output.append("Custom Fields:")
        output.extend(custom_fields)

    output.append("-" * 50)
    output.append("\nFull case data (JSON):")
    output.append(json.dumps(case, indent=2))
    return "\n".join(output)


@mcp.tool()
async def get_test_case(project_id: int, case_id: int, folder_id: Optional[int] = None) -> str:
    """
    Get details of a specific test case including its steps and custom fields.
    Useful for verifying created test cases or understanding the structure.
    
    Args:
        project_id: The project ID.
        case_id: The test case ID.
        folder_id: Optional folder ID to search first. Speeds up lookup for older cases.
    """
    if not TESTMO_BASE_URL:
        return "Error: TESTMO_BASE_URL is not configured."

    async with httpx.AsyncClient() as client:
        try:
            single_url = f"{clean_url(TESTMO_BASE_URL)}/projects/{project_id}/cases/{case_id}"
            single_response = await client.get(single_url, headers=get_headers())
            if single_response.status_code == 200:
                single_data = single_response.json()
                case = single_data.get("result", single_data)
                if isinstance(case, dict) and case.get("id"):
                    return _format_test_case_details(case_id, case)

            case = None
            page = 1
            while page <= 20 and case is None:
                url = (
                    f"{clean_url(TESTMO_BASE_URL)}/projects/{project_id}/cases"
                    f"?expands=templates,folders&limit=100&page={page}"
                    f"&sort=repository_cases:id&order=desc"
                )
                if folder_id:
                    url += f"&folder_id={folder_id}"
                response = await client.get(url, headers=get_headers())
                response.raise_for_status()
                data = response.json()
                cases = data.get("result", [])
                for c in cases:
                    if isinstance(c, dict) and c.get('id') == case_id:
                        case = c
                        break
                if not cases or len(cases) < 100:
                    break
                page += 1
            
            if not case:
                return f"Test case with ID {case_id} not found after searching {page} page(s)."
            
            return _format_test_case_details(case_id, case)
        except httpx.HTTPStatusError as e:
            return f"API Error: {e.response.status_code} - {e.response.text}"
        except Exception as e:
            return f"Error: {str(e)}"


@mcp.tool()
async def list_test_cases(
    project_id: int,
    folder_id: Optional[int] = None,
    limit: int = 25
) -> str:
    """
    List test cases in a project, optionally filtered by folder.
    
    Args:
        project_id: The project ID.
        folder_id: Optional folder ID to filter cases.
        limit: Maximum number of cases to return (default 25).
    """
    if not TESTMO_BASE_URL:
        return "Error: TESTMO_BASE_URL is not configured."

    url = f"{clean_url(TESTMO_BASE_URL)}/projects/{project_id}/cases?limit={limit}"
    if folder_id:
        url += f"&folder_id={folder_id}"
    
    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(url, headers=get_headers())
            response.raise_for_status()
            data = response.json()
            
            cases = data.get("result", [])
            if not cases:
                return "No test cases found."
            
            # Handle page info safely
            page_info = data.get("page")
            if isinstance(page_info, dict):
                total = page_info.get('total', '?')
            else:
                total = '?'
            
            output = [f"Test Cases (showing {len(cases)} of {total}):"]
            output.append("-" * 50)
            
            for c in cases:
                # Handle case where c might be just an ID or a full object
                if isinstance(c, dict):
                    output.append(f"ID: {c.get('id')} | Key: {c.get('key')} | Name: {c.get('name')}")
                else:
                    output.append(f"ID: {c}")
            
            return "\n".join(output)
        except httpx.HTTPStatusError as e:
            return f"API Error: {e.response.status_code} - {e.response.text}"
        except Exception as e:
            return f"Error: {str(e)}"


@mcp.tool()
async def update_test_case(
    project_id: int,
    case_id: int,
    name: Optional[str] = None,
    folder_id: Optional[int] = None,
    state_id: Optional[int] = None,
    estimate: Optional[int] = None,
    custom_expiration_date: Optional[str] = None,
    description: Optional[str] = None,
    steps: Optional[str] = None,
    steps_json: Optional[str] = None,
    priority_id: Optional[int] = None
) -> str:
    """
    Update an existing test case, including description and steps.
    
    Args:
        project_id: The project ID.
        case_id: The test case ID to update.
        name: New name for the test case.
        folder_id: New folder ID.
        state_id: New state ID.
        estimate: New estimate in minutes (e.g., 60 for 1 hour, 480 for 8 hours/1 day).
        custom_expiration_date: Expiration date in YYYY-MM-DD format. Include this
            when Expiration Date is configured as a required Testmo custom field.
            Falls back to TESTMO_DEFAULT_EXPIRATION_DATE when set.
        description: New description/preconditions HTML or text.
        steps: Replacement steps using "1. Action | Expected: result" format.
        steps_json: Replacement steps as JSON array. Overrides `steps` when both are set.
        priority_id: New priority (1=Low, 2=Medium, 3=High, 4=Critical).
    """
    if not TESTMO_BASE_URL:
        return "Error: TESTMO_BASE_URL is not configured."

    url = f"{clean_url(TESTMO_BASE_URL)}/projects/{project_id}/cases"

    try:
        payload = _build_update_test_case_payload(
            case_id=case_id,
            name=name,
            folder_id=folder_id,
            state_id=state_id,
            estimate=estimate,
            custom_expiration_date=custom_expiration_date,
            description=description,
            steps=steps,
            steps_json=steps_json,
            priority_id=priority_id
        )
    except json.JSONDecodeError as e:
        return f"Invalid JSON for steps: {str(e)}"

    async with httpx.AsyncClient() as client:
        try:
            response = await client.patch(url, json=payload, headers=get_headers())
            response.raise_for_status()
            results = response.json().get("result", [])
            if results:
                result = results[0]
                return f"Success! Test Case Updated.\nID: {result.get('id')}\nName: {result.get('name')}"
            return "Test case updated but no result returned."
        except httpx.HTTPStatusError as e:
            return f"Failed to update test case: {e.response.text}"
        except Exception as e:
            return f"Error: {str(e)}"


@mcp.tool()
async def delete_test_cases(project_id: int, case_ids: str) -> str:
    """
    Delete one or more test cases.
    
    Args:
        project_id: The project ID.
        case_ids: Comma-separated list of case IDs to delete.
    """
    if not TESTMO_BASE_URL:
        return "Error: TESTMO_BASE_URL is not configured."

    try:
        ids = [int(id.strip()) for id in case_ids.split(",")]
    except ValueError:
        return "Invalid case_ids format. Please provide comma-separated integers."

    url = f"{clean_url(TESTMO_BASE_URL)}/projects/{project_id}/cases"
    
    payload = {"ids": ids}

    async with httpx.AsyncClient() as client:
        try:
            response = await client.request("DELETE", url, json=payload, headers=get_headers())
            response.raise_for_status()
            return f"Success! Deleted {len(ids)} test case(s)."
        except httpx.HTTPStatusError as e:
            return f"Failed to delete test cases: {e.response.text}"
        except Exception as e:
            return f"Error: {str(e)}"


@mcp.tool()
async def create_manual_test_run(
    project_id: int,
    name: str,
    description: Optional[str] = None,
    milestone_id: Optional[int] = None,
    case_ids: Optional[str] = None,
    include_all: bool = False
) -> str:
    """
    Create a manual test run for selected cases or the whole project.

    Args:
        project_id: The project ID.
        name: Name of the test run.
        description: Optional run note/description.
        milestone_id: Optional milestone to attach.
        case_ids: Comma-separated repository case IDs to include.
        include_all: When true, include all project cases. Ignored when case_ids is set.
    """
    if not TESTMO_BASE_URL:
        return "Error: TESTMO_BASE_URL is not configured."

    payload: Dict[str, Any] = {"name": name}
    if description:
        payload["note"] = description
    if milestone_id is not None:
        payload["milestone_id"] = milestone_id

    parsed_case_ids: List[int] = []
    if case_ids:
        try:
            parsed_case_ids = [int(item.strip()) for item in case_ids.split(",") if item.strip()]
        except ValueError:
            return "Invalid case_ids format. Please provide comma-separated integers."

    if parsed_case_ids:
        payload["include_all"] = False
        payload["cases"] = parsed_case_ids
    else:
        payload["include_all"] = include_all

    url = f"{clean_url(TESTMO_BASE_URL)}/projects/{project_id}/runs"
    async with httpx.AsyncClient() as client:
        try:
            response = await client.post(url, json=payload, headers=get_headers())
            response.raise_for_status()
            data = response.json()
            run_id = _extract_run_id(data.get("result", data))
            if run_id:
                return (
                    f"Success! Test Run Created.\nID: {run_id}\nName: {name}\n"
                    f"Link: {TESTMO_BASE_URL}/runs/view/{run_id}"
                )
            return f"Test run created.\nResponse:\n{json.dumps(data, indent=2)}"
        except httpx.HTTPStatusError as e:
            return f"Failed to create test run: {e.response.text}"
        except Exception as e:
            return f"Error: {str(e)}"


@mcp.tool()
async def get_result_statuses(project_id: int) -> str:
    """
    List result statuses for a project so pass/fail IDs can be recorded correctly.
    """
    if not TESTMO_BASE_URL:
        return "Error: TESTMO_BASE_URL is not configured."

    url = f"{clean_url(TESTMO_BASE_URL)}/projects/{project_id}/statuses"
    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(url, headers=get_headers())
            response.raise_for_status()
            statuses = response.json().get("result", [])
            if not statuses:
                return "No result statuses found."
            output = [f"Result statuses for Project {project_id}:"]
            output.append("-" * 50)
            for status in statuses:
                active = "active" if status.get("is_active", True) else "inactive"
                passed = "passed" if status.get("is_passed") else ""
                failed = "failed" if status.get("is_failed") else ""
                flags = ", ".join(item for item in [active, passed, failed] if item)
                output.append(
                    f"ID: {status.get('id')} | Name: {status.get('name')} | "
                    f"System: {status.get('system_name')} | {flags}"
                )
            return "\n".join(output)
        except httpx.HTTPStatusError as e:
            return f"API Error: {e.response.status_code} - {e.response.text}"
        except Exception as e:
            return f"Error: {str(e)}"


@mcp.tool()
async def list_run_tests(run_id: int, limit: int = 100) -> str:
    """
    List tests in a manual run, including repository case IDs needed to record results.
    """
    if not TESTMO_BASE_URL:
        return "Error: TESTMO_BASE_URL is not configured."

    url = f"{clean_url(TESTMO_BASE_URL)}/runs/{run_id}/tests?limit={limit}"
    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(url, headers=get_headers())
            response.raise_for_status()
            tests = response.json().get("result", [])
            if not tests:
                return "No tests found in this run."
            output = [f"Tests in Run {run_id}:"]
            output.append("-" * 50)
            for test in tests:
                case_id = test.get("case_id") or test.get("repository_case_id")
                output.append(
                    f"Test ID: {test.get('id')} | Case ID: {case_id} | "
                    f"Name: {test.get('name')} | Status ID: {test.get('status_id')}"
                )
            return "\n".join(output)
        except httpx.HTTPStatusError as e:
            return f"API Error: {e.response.status_code} - {e.response.text}"
        except Exception as e:
            return f"Error: {str(e)}"


async def _find_run_test_id(client: httpx.AsyncClient, run_id: int, case_id: int) -> Optional[int]:
    urls = [
        f"{clean_url(TESTMO_BASE_URL)}/runs/{run_id}/tests?case_id={case_id}&limit=100",
        f"{clean_url(TESTMO_BASE_URL)}/runs/{run_id}/tests?limit=100"
    ]
    for url in urls:
        response = await client.get(url, headers=get_headers())
        if response.status_code != 200:
            continue
        tests = response.json().get("result", [])
        for test in tests:
            if test.get("case_id") == case_id or test.get("repository_case_id") == case_id:
                return test.get("id")
        if "case_id=" not in url:
            for test in tests:
                case = test.get("case") or {}
                if isinstance(case, dict) and case.get("id") == case_id:
                    return test.get("id")
    return None


@mcp.tool()
async def add_test_result(
    project_id: int,
    run_id: int,
    case_id: int,
    status: str,
    comment: Optional[str] = None,
    elapsed: Optional[int] = None
) -> str:
    """
    Record a pass/fail (or other) result for a case in a manual test run.

    Args:
        project_id: Project ID, used to resolve status names such as passed/failed.
        run_id: Manual test run ID.
        case_id: Repository case ID.
        status: Status name (`passed`, `failed`, `blocked`) or numeric status ID.
        comment: Optional result comment/evidence.
        elapsed: Optional elapsed time in seconds.
    """
    if not TESTMO_BASE_URL:
        return "Error: TESTMO_BASE_URL is not configured."

    async with httpx.AsyncClient() as client:
        try:
            status_response = await client.get(
                f"{clean_url(TESTMO_BASE_URL)}/projects/{project_id}/statuses",
                headers=get_headers()
            )
            status_response.raise_for_status()
            statuses = status_response.json().get("result", [])
            status_id = _match_status_id(statuses, status)
            if status_id is None:
                available = ", ".join(
                    f"{item.get('id')}={item.get('name')}" for item in statuses
                )
                return f"Unknown status '{status}'. Available: {available}"

            run_test_id = await _find_run_test_id(client, run_id, case_id)
            if not run_test_id:
                return (
                    f"Could not find case {case_id} in run {run_id}. "
                    "Confirm the case is included in the run with list_run_tests."
                )

            payload: Dict[str, Any] = {"status_id": status_id}
            if comment:
                payload["comment"] = comment
                payload["note"] = comment
            if elapsed is not None:
                payload["elapsed"] = elapsed

            url = f"{clean_url(TESTMO_BASE_URL)}/runs/{run_id}/tests/{run_test_id}/results"
            response = await client.post(url, json=payload, headers=get_headers())
            response.raise_for_status()
            result = response.json().get("result", response.json())
            result_id = result.get("id") if isinstance(result, dict) else None
            return (
                f"Success! Result recorded.\nRun ID: {run_id}\nCase ID: {case_id}\n"
                f"Test ID: {run_test_id}\nStatus ID: {status_id}"
                + (f"\nResult ID: {result_id}" if result_id else "")
            )
        except httpx.HTTPStatusError as e:
            return f"Failed to record result: {e.response.text}"
        except Exception as e:
            return f"Error: {str(e)}"


@mcp.tool()
async def list_test_runs(project_id: int, limit: int = 25) -> str:
    """
    List test runs in a project.
    
    Args:
        project_id: The project ID.
        limit: Maximum number of runs to return.
    """
    if not TESTMO_BASE_URL:
        return "Error: TESTMO_BASE_URL is not configured."

    url = f"{clean_url(TESTMO_BASE_URL)}/projects/{project_id}/runs?limit={limit}"
    
    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(url, headers=get_headers())
            response.raise_for_status()
            data = response.json()
            
            runs = data.get("result", [])
            if not runs:
                return "No test runs found."
            
            output = ["Test Runs:"]
            output.append("-" * 50)
            for r in runs:
                output.append(f"ID: {r['id']} | Name: {r['name']} | Status: {r.get('status_id')}")
            
            return "\n".join(output)
        except httpx.HTTPStatusError as e:
            return f"API Error: {e.response.status_code} - {e.response.text}"
        except Exception as e:
            return f"Error: {str(e)}"


@mcp.tool()
async def get_milestones(project_id: int) -> str:
    """
    Get milestones for a project. Use milestone IDs when creating test runs.
    """
    if not TESTMO_BASE_URL:
        return "Error: TESTMO_BASE_URL is not configured."

    url = f"{clean_url(TESTMO_BASE_URL)}/projects/{project_id}/milestones"

    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(url, headers=get_headers())
            response.raise_for_status()
            data = response.json()
            
            milestones = data.get("result", [])
            if not milestones:
                return "No milestones found in this project."
            
            output = [f"Milestones for Project {project_id}:"]
            output.append("-" * 50)
            for m in milestones:
                completed = " (Completed)" if m.get('is_completed') else ""
                output.append(f"ID: {m['id']} | Name: {m['name']}{completed}")
            
            return "\n".join(output)
        except httpx.HTTPStatusError as e:
            return f"API Error: {e.response.status_code} - {e.response.text}"
        except Exception as e:
            return f"Error: {str(e)}"


@mcp.tool()
async def debug_api_test(project_id: int) -> str:
    """
    Debug tool to test API connectivity and retrieve template/field information.
    Use this to troubleshoot issues with test case creation.
    """
    if not TESTMO_BASE_URL:
        return "Error: TESTMO_BASE_URL is not configured."

    output = ["=== Testmo API Debug Information ===\n"]
    output.append(f"Base URL: {TESTMO_BASE_URL}")
    output.append(f"API Endpoint: {clean_url(TESTMO_BASE_URL)}")
    output.append("")

    async with httpx.AsyncClient() as client:
        # Test basic connectivity
        try:
            url = f"{clean_url(TESTMO_BASE_URL)}/projects/{project_id}"
            response = await client.get(url, headers=get_headers())
            response.raise_for_status()
            project = response.json().get("result", {})
            output.append(f"✓ Project found: {project.get('name')} (ID: {project_id})")
        except Exception as e:
            output.append(f"✗ Project access failed: {str(e)}")
            return "\n".join(output)

        # Get templates
        try:
            url = f"{clean_url(TESTMO_BASE_URL)}/projects/{project_id}/cases?expands=templates&limit=1"
            response = await client.get(url, headers=get_headers())
            response.raise_for_status()
            data = response.json()
            templates = data.get("expands", {}).get("templates", [])
            output.append(f"\n✓ Templates found: {len(templates)}")
            for t in templates:
                default = " [DEFAULT]" if t.get('is_default') else ""
                output.append(f"   - ID {t['id']}: {t['name']}{default}")
        except Exception as e:
            output.append(f"✗ Template fetch failed: {str(e)}")

        # Get folders
        try:
            url = f"{clean_url(TESTMO_BASE_URL)}/projects/{project_id}/folders"
            response = await client.get(url, headers=get_headers())
            response.raise_for_status()
            folders = response.json().get("result", [])
            output.append(f"\n✓ Folders found: {len(folders)}")
            for f in folders[:5]:  # Show first 5
                output.append(f"   - ID {f['id']}: {f['name']}")
            if len(folders) > 5:
                output.append(f"   ... and {len(folders) - 5} more")
        except Exception as e:
            output.append(f"✗ Folder fetch failed: {str(e)}")

        output.append("\n=== Recommendations ===")
        output.append("1. Use get_project_templates to find the 'Case (steps)' template ID")
        output.append("2. Always specify template_id when creating test cases with steps")
        output.append("3. Steps should be formatted as: '1. Step | Expected: Result'")
        
        # Get a sample test case to see actual field structure
        try:
            url = f"{clean_url(TESTMO_BASE_URL)}/projects/{project_id}/cases?limit=1&sort=repository_cases:id&order=desc"
            response = await client.get(url, headers=get_headers())
            response.raise_for_status()
            data = response.json()
            cases = data.get("result", [])
            if cases and isinstance(cases[0], dict):
                output.append("\n=== Sample Test Case Structure ===")
                sample_case = cases[0]
                # Show all custom fields
                custom_fields = {k: v for k, v in sample_case.items() if k.startswith('custom_')}
                if custom_fields:
                    output.append("Custom fields found in existing case:")
                    for k, v in custom_fields.items():
                        output.append(f"   {k}: {type(v).__name__} = {json.dumps(v)[:100]}")
        except Exception as e:
            output.append(f"\n✗ Sample case fetch failed: {str(e)}")
        
    return "\n".join(output)


@mcp.tool()
async def create_test_case_raw(
    project_id: int,
    payload_json: str
) -> str:
    """
    EXPERIMENTAL: Create a test case with a raw JSON payload.
    Use this to experiment with different field names and formats.
    
    Args:
        project_id: The project ID.
        payload_json: Raw JSON object for the test case. Must include at least 'name'.
    
    Example payload_json:
        '{
            "name": "Test Case Title",
            "template_id": 2,
            "folder_id": 17,
            "custom_description": "Description text",
            "custom_steps": [{"content": "Step 1", "expected": "Result 1"}]
        }'
    
    This tool will wrap your payload in the required {"cases": [...]} structure.
    """
    if not TESTMO_BASE_URL:
        return "Error: TESTMO_BASE_URL is not configured."

    try:
        payload = json.loads(payload_json)
    except json.JSONDecodeError as e:
        return f"Invalid JSON payload: {str(e)}"
    
    if "name" not in payload:
        return "Error: payload must include 'name' field"

    url = f"{clean_url(TESTMO_BASE_URL)}/projects/{project_id}/cases"
    request_body = {"cases": [payload]}

    async with httpx.AsyncClient() as client:
        try:
            response = await client.post(url, json=request_body, headers=get_headers())
            response.raise_for_status()
            results = response.json().get("result", [])
            
            output = []
            if results and len(results) > 0:
                result = results[0]
                case_id = result.get('id')
                output.append(f"Success! Test Case Created.")
                output.append(f"ID: {case_id}")
                output.append(f"Link: {TESTMO_BASE_URL}/cases/view/{case_id}")
                output.append(f"\nResponse data:")
                output.append(json.dumps(result, indent=2))
            else:
                output.append("Test case created but no result returned.")
            
            output.append(f"\n--- Request sent ---")
            output.append(json.dumps(request_body, indent=2))
            
            return "\n".join(output)
        except httpx.HTTPStatusError as e:
            error_output = [f"Failed to create test case: {e.response.text}"]
            error_output.append(f"\n--- Request sent ---")
            error_output.append(json.dumps(request_body, indent=2))
            return "\n".join(error_output)
        except Exception as e:
            return f"Error: {str(e)}"


if __name__ == "__main__":
    mcp.run()
