/**
 * The password rules that registration shows as a checklist while the user types. They are the
 * old requirement list and mirror the server's validators, but only as advice: the server stays
 * the authority, and it also rejects common passwords and ones too similar to the username.
 */

export type PasswordRuleId = 'length' | 'number' | 'capital';

export type PasswordRule = {
	id: PasswordRuleId;
	label: string;
	test: (password: string) => boolean;
};

/** Django's `MinimumLengthValidator` default. */
export const MIN_PASSWORD_LENGTH = 8;

export const PASSWORD_RULES: readonly PasswordRule[] = [
	{
		id: 'length',
		label: `At least ${MIN_PASSWORD_LENGTH} characters`,
		// Characters, like Python's `len()`, rather than UTF-16 code units
		test: (password) => [...password].length >= MIN_PASSWORD_LENGTH
	},
	{
		id: 'number',
		label: 'Contains a number',
		// Close to Python's `str.isnumeric()`, which the server uses
		test: (password) => /\p{N}/u.test(password)
	},
	{
		id: 'capital',
		label: 'Contains a capital letter',
		// The property behind Python's `str.isupper()`
		test: (password) => /\p{Uppercase}/u.test(password)
	}
];

/** Each rule, and whether `password` meets it. */
export function checkPassword(password: string) {
	return PASSWORD_RULES.map(({ id, label, test }) => ({ id, label, met: test(password) }));
}
