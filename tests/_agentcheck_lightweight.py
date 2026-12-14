"""Permit isolated stdlib tests to import new AgentCheck submodules.

The installed project normally provides optional LangChain dependencies. These
minimal contract tests deliberately avoid importing the package initializer so
they remain runnable in a bare Python environment.
"""

import sys
import types
from pathlib import Path


package = types.ModuleType("agentcheck")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "agentcheck")]
sys.modules.setdefault("agentcheck", package)
