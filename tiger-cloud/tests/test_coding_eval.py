from tiger_cloud.coding_eval import CodingEvaluationCase, evaluate_python_source


def test_static_coding_eval_accepts_valid_required_function_and_imports():
    case = CodingEvaluationCase(
        case_id="hash", prompt="write a hash helper",
        required_functions=["sha256_file"], required_imports=["hashlib"],
    )
    result = evaluate_python_source(
        "import hashlib\ndef sha256_file(path):\n    return hashlib.sha256(path).hexdigest()\n",
        case,
    )
    assert result.passed is True
    assert result.syntax_valid is True


def test_static_coding_eval_reports_missing_function_and_import():
    case = CodingEvaluationCase(
        case_id="hash", prompt="write a hash helper",
        required_functions=["sha256_file"], required_imports=["hashlib"],
    )
    result = evaluate_python_source("def other():\n    return 1\n", case)
    assert result.passed is False
    assert result.missing_functions == ["sha256_file"]
    assert result.missing_imports == ["hashlib"]


def test_static_coding_eval_rejects_invalid_syntax_without_execution():
    case = CodingEvaluationCase(case_id="syntax", prompt="write code")
    result = evaluate_python_source("def broken(:\n    pass", case)
    assert result.passed is False
    assert result.syntax_valid is False
    assert result.error == "Generated Python source has invalid syntax"
