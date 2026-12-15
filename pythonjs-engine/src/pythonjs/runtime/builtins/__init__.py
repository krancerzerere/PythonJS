"""Standard library built-in installers for PythonJS."""

from .array_builtin import install_array_builtins
from .collections import install_collection_builtins
from .date_builtin import install_date_builtins
from .error_builtin import install_error_builtins
from .globals import format_js_value, install_global_builtins
from .intl_builtin import install_intl_builtins
from .json_builtin import install_json_builtins
from .math_builtin import install_math_builtins
from .number_builtin import install_number_and_boolean_builtins
from .object_builtin import install_object_builtins
from .promise_builtin import install_promise_builtins
from .regexp_builtin import install_regexp_builtins
from .string_builtin import install_string_builtins
from .typedarray_builtin import install_typedarray_builtins

__all__ = [
    "format_js_value",
    "install_all_builtins",
]


def install_all_builtins(interp: object) -> None:
    """Install the complete JavaScript standard library on an Interpreter instance."""
    install_global_builtins(interp)
    install_object_builtins(interp)
    install_number_and_boolean_builtins(interp)
    install_string_builtins(interp)
    install_array_builtins(interp)
    install_math_builtins(interp)
    install_json_builtins(interp)
    install_date_builtins(interp)
    install_regexp_builtins(interp)
    install_collection_builtins(interp)
    install_promise_builtins(interp)
    install_typedarray_builtins(interp)
    install_intl_builtins(interp)
    interp.error_prototypes = install_error_builtins(interp)  # type: ignore[attr-defined]
