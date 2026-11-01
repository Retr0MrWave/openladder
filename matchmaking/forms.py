from django import forms
from django.core.exceptions import ValidationError


class MatchFormatField(forms.CharField):
    """
    A match format typed as team sizes separated by commas, e.g. "2,2" for two
    teams of two, cleaned to a list of ints. The model field's validator checks
    the sizes.
    """

    default_error_messages = {
        "invalid": "Enter the team sizes as whole numbers separated by commas, e.g. 2,2.",
    }

    def prepare_value(self, value):
        # A list from the model; a string the user typed is shown as it is
        if isinstance(value, list):
            return ",".join(str(size) for size in value)
        return value

    def to_python(self, value):
        value = super().to_python(value)
        if value in self.empty_values:
            return value
        try:
            return [int(size) for size in value.split(",")]
        except ValueError:
            raise ValidationError(self.error_messages["invalid"], code="invalid") from None
