import json
from collections.abc import Mapping, Sequence
from typing import Any
import httpx
from milk_man import work_path
from milk_man.config import get_client_port


TestData = Mapping[str, Any]
NamedTest = tuple[str, TestData]


def check_exists() -> bool:
    """Return True if tester.json exists."""
    return work_path.tester_file().exists()


def get_all_tests() -> dict[str, TestData] | str:
    """Load all tests from tester.json; {} if missing, or an error string if unreadable."""
    tests_file = work_path.tester_file()
    if not tests_file.exists():
        return {}

    try:
        with tests_file.open(encoding="utf-8") as file:
            tests = json.load(file)
    except (OSError, json.JSONDecodeError) as error:
        return f"Error reading tests file: {error}"
    if not isinstance(tests, dict):
        return "Error reading tests file: the top-level value must be a JSON object."
    return tests


def _send_named_test(test_name: str, test_data: TestData) -> str:
    """Send one test's HTTP request and return a result message.

    If the test has an 'expected' value, the response is validated against it.
    """
    url = test_data.get("url")
    method = test_data.get("method", "GET").upper()
    headers = test_data.get("headers", {})
    body = test_data.get("body")

    try:
        response = httpx.request(method, url, headers=headers, data=body)
    except (httpx.HTTPError, TypeError, ValueError) as error:
        return f"Failed to send test '{test_name}': {error}"

    expected = test_data.get("expected")
    if expected is not None:
        actual = {
            "status_code": response.status_code,
            "body": _response_body(response),
        }
        return validate_expected_response(test_name, expected, actual)

    return f"Test '{test_name}' sent. Status code: {response.status_code}"


def _response_body(response: httpx.Response) -> Any:
    """Return the response body parsed as JSON, or as text if it is not JSON."""
    try:
        return response.json()
    except ValueError:
        return response.text


def send_all_tests() -> str:
    """Run every test in tester.json and return the combined results."""
    if not check_exists():
        return "No tests found. Please create a test file first."

    tests = get_all_tests()
    if isinstance(tests, str):
        return tests

    messages = [
        _send_named_test(test_name, test_data)
        for test_name, test_data in tests.items()
    ]
    return "\n".join(messages)


def send_test(test_name: str) -> str:
    """Run one named test from tester.json and return its result."""
    if not check_exists():
        return "No tests found. Please create a test file first."

    tests = get_all_tests()
    if isinstance(tests, str):
        return tests
    if test_name not in tests:
        return f"Test '{test_name}' not found."

    return _send_named_test(test_name, tests[test_name])


def send_few_tests(tests: Sequence[NamedTest]) -> str:
    """Run a sequence of (name, data) tests and return the combined results."""
    if not check_exists():
        return "No tests found. Please create a test file first."

    messages: list[str] = []
    for test in tests:
        if len(test) != 2:
            messages.append(
                f"Invalid test format: {test}. "
                "Expected a tuple of (test_name, test_data)."
            )
            continue

        test_name, test_data = test
        messages.append(_send_named_test(test_name, test_data))

    return "\n".join(messages)


def validate_expected_response(
    test_name: str, expected: Any, actual: TestData
) -> str:
    """Compare an actual response to the expected one and return a PASSED/FAILED message.

    An integer expected value is treated as just a status code.
    """
    if isinstance(expected, int):
        if expected == actual.get("status_code"):
            return f"[green]PASSED[/] '{test_name}'. Response matched expected result."
        expected = {"status_code": expected}

    if expected == actual:
        return f"[green]PASSED[/] '{test_name}'. Response matched expected result."

    return (
        f"[red]FAILED[/] '{test_name}'. Response did not match expected result.\n"
        f"Expected: {json.dumps(expected, indent=2)}\n"
        f"Actual: {json.dumps(actual, indent=2)}"
    )


def make_templates() -> str:
    """Generate tester.json test templates from endpoints.json."""
    templates_file = work_path.tester_file()
    endpoints_file = work_path.endpoints_file()

    if not endpoints_file.exists():
        return "Error: No endpoints.json found. Run a scan or import first."

    try:
        with open(endpoints_file, "r", encoding="utf-8") as ef:
            endpoints = json.load(ef)
    except (OSError, json.JSONDecodeError) as e:
        return f"Error reading endpoints file: {e}"

    base_url = f"http://127.0.0.1:{get_client_port()}"
    templates_file.parent.mkdir(parents=True, exist_ok=True)
    with open(templates_file, "w", encoding="utf-8") as tf:
        write_data = {}
        for endpoint in endpoints:
            route = endpoint.get("route") or "/"
            clean_route = route.strip("/").replace("/", "-") or "root"
            method = endpoint.get("method") or "GET"
            test_name = f"{clean_route}-{method.lower()}"
            path = endpoint.get("example_route") or route
            test_data = {
                # tester.json needs a complete URL; the stored routes are paths.
                "url": f"{base_url}/{path.lstrip('/')}",
                "method": method,
                "body": endpoint.get("body", None),
                # A bare int checks only the status code. A {"status_code": N}
                # object would also compare the body, so it could never pass.
                # Observed status first, then the documented one, then 200.
                "expected": endpoint.get("response_status")
                or endpoint.get("documented_status")
                or 200,
            }
            write_data[test_name] = test_data

        tf.write(json.dumps(write_data, indent=4))

    return f"Test templates created in {templates_file}. Please edit them as needed."
