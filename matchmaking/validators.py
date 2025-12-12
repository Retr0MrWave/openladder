from django.core.exceptions import ValidationError


class CustomPasswordValidator:
    @staticmethod
    def validate(password, user=None):
        if not any(char.isupper() for char in password):
            raise ValidationError('Password must contain a capital letter')

        if not any(char.isnumeric() for char in password):
            raise ValidationError('Password must contain a number')

    @staticmethod
    def get_help_text():
        return ""
