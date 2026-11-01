from django.core.exceptions import ValidationError


class CustomPasswordValidator:
    """Require a capital letter and a number, reporting every missing one at once."""

    @staticmethod
    def validate(password, user=None):
        errors = []
        if not any(char.isupper() for char in password):
            errors.append(
                ValidationError(
                    "Password must contain a capital letter", code="password_no_uppercase"
                )
            )

        if not any(char.isnumeric() for char in password):
            errors.append(
                ValidationError("Password must contain a number", code="password_no_digit")
            )

        if errors:
            raise ValidationError(errors)

    @staticmethod
    def get_help_text():
        return "Your password must contain a capital letter and a number."
