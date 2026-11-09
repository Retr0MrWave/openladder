import { describe, expect, it } from 'vitest';
import { checkPassword, PASSWORD_RULES } from './password-rules';

const met = (password: string) =>
	Object.fromEntries(checkPassword(password).map(({ id, met }) => [id, met]));

describe('the password rules', () => {
	it('are the old requirement list, in order', () => {
		expect(PASSWORD_RULES.map(({ label }) => label)).toEqual([
			'At least 8 characters',
			'Contains a number',
			'Contains a capital letter'
		]);
	});

	it('are all unmet for an empty password', () => {
		expect(met('')).toEqual({ length: false, number: false, capital: false });
	});

	it('are all met for a good password', () => {
		expect(met('Tennis4ever')).toEqual({ length: true, number: true, capital: true });
	});

	it.each([
		['seven77', false],
		['eight888', true],
		// Characters, as the server counts them, not UTF-16 code units
		['😀😀😀😀😀😀😀', false],
		['😀😀😀😀😀😀😀😀', true]
	])('count the length of %s', (password, long) => {
		expect(met(password).length).toBe(long);
	});

	it.each([
		['abc1', true],
		['abc', false],
		['abc٣', true], // an Arabic-Indic digit
		['abc½', true] // a numeric character that isn't a digit
	])('find a number in %s', (password, number) => {
		expect(met(password).number).toBe(number);
	});

	it.each([
		['Abc', true],
		['abc', false],
		['ÉTÉ', true],
		['ПАРОЛЬ', true],
		['ß', false],
		['123', false]
	])('find a capital letter in %s', (password, capital) => {
		expect(met(password).capital).toBe(capital);
	});

	it('never trim or change the password', () => {
		expect(met('  Ab1   ')).toEqual({ length: true, number: true, capital: true });
	});
});
