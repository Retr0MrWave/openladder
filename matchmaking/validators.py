from django.core.exceptions import ValidationError


def validate_match_format(value):
    """
    A queue's match format: each team's size, e.g. `[2, 2]` for two teams of
    two. A match needs at least two teams, each of at least one player.
    """
    if not isinstance(value, list):
        raise ValidationError("Enter the team sizes as a list, e.g. [2, 2].", code="not_a_list")
    if len(value) < 2:
        raise ValidationError("A match needs at least two teams.", code="too_few_teams")
    # `type()`, not `isinstance()`: True is an int too
    if not all(type(size) is int and size >= 1 for size in value):
        raise ValidationError(
            "Each team size must be a whole number of at least 1.", code="invalid_team_size"
        )


class CustomPasswordValidator:
    """Require a capital letter and a number, reporting every missing one at once."""

    @staticmethod
    def validate(password, user=None):
        errors = []
        if not any(char.isupper() for char in password):
            errors.append(
                ValidationError(
                    "Password must contain a capital letter.", code="password_no_uppercase"
                )
            )

        if not any(char.isnumeric() for char in password):
            errors.append(
                ValidationError("Password must contain a number.", code="password_no_digit")
            )

        if errors:
            raise ValidationError(errors)

    @staticmethod
    def get_help_text():
        return "Your password must contain a capital letter and a number."
