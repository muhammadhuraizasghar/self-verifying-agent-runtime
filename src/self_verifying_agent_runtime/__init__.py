"""An agent runtime with a verifier step in the loop, budget-aware
planning, and measured task-success evaluation.
"""

from .evaluation import EvaluationReport, benchmark_suite, run_evaluation
from .planner import Planner, ReferencePlanner
from .runtime import AgentRuntime, Executor
from .tools import Tool, ToolRegistry, default_registry
from .types import (
    Budget,
    FailureCategory,
    Feedback,
    Plan,
    RunResult,
    Step,
    Task,
    ToolCall,
    ToolResult,
    VerificationResult,
)
from .verifier import (
    CompositeVerifier,
    NoProgressVerifier,
    PredicateVerifier,
    SchemaVerifier,
    Verifier,
    default_verifier,
)

__version__ = "0.1.0"

__all__ = [
    "AgentRuntime",
    "Budget",
    "CompositeVerifier",
    "EvaluationReport",
    "Executor",
    "FailureCategory",
    "Feedback",
    "NoProgressVerifier",
    "Plan",
    "Planner",
    "PredicateVerifier",
    "ReferencePlanner",
    "RunResult",
    "SchemaVerifier",
    "Step",
    "Task",
    "Tool",
    "ToolCall",
    "ToolRegistry",
    "ToolResult",
    "VerificationResult",
    "Verifier",
    "__version__",
    "benchmark_suite",
    "default_registry",
    "default_verifier",
    "run_evaluation",
]
