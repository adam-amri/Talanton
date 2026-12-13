"""Input workbooks: value any company from accounts typed in Excel."""

from .reader import InputFile, InputFileError, read_input_file
from .template import write_template

__all__ = ["InputFile", "InputFileError", "read_input_file", "write_template"]
