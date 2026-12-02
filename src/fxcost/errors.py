"""Custom exceptions with actionable messages."""


class FxCostError(Exception):
    """Base class for all fxcost errors."""


class SourceUnavailableError(FxCostError):
    """A data source could not be reached or returned an unusable response."""


class DataValidationError(FxCostError):
    """Data failed one of the validation checks."""


class ConfigError(FxCostError):
    """A config file or override is malformed."""
