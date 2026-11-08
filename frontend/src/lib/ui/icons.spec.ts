import { describe, expect, it } from 'vitest';
import { ICON_IMAGES, iconCssUrl, iconInitial, iconUrl, isIconKey } from './icons';

// Not icon keys, including names every object inherits
const UNKNOWN = ['', 'tennis', 'Person', 'toString', 'constructor', '__proto__', 'hasOwnProperty'];

describe('ICON_IMAGES', () => {
	it('has an image for each key the API sends', () => {
		// The choices of `Icon` in matchmaking/models.py
		expect(Object.keys(ICON_IMAGES)).toEqual(['ping_pong', 'person', 'group']);
	});

	it('maps each key to its own image', () => {
		// Vite inlines small images as data URLs, and links the rest
		const png = /^data:image\/png[;,]|\.png$/;
		const svg = /^data:image\/svg\+xml[;,]|\.svg$/;
		expect(ICON_IMAGES.ping_pong).toMatch(png);
		expect(ICON_IMAGES.person).toMatch(svg);
		expect(ICON_IMAGES.group).toMatch(svg);
		expect(new Set(Object.values(ICON_IMAGES)).size).toBe(3);
	});
});

describe('isIconKey', () => {
	it('accepts the keys', () => {
		for (const key of ['ping_pong', 'person', 'group']) expect(isIconKey(key)).toBe(true);
	});

	it('rejects anything else', () => {
		for (const key of [...UNKNOWN, null, undefined]) expect(isIconKey(key)).toBe(false);
	});
});

describe('iconUrl', () => {
	it("is the key's image", () => {
		expect(iconUrl('ping_pong')).toBe(ICON_IMAGES.ping_pong);
		expect(iconUrl('person')).toBe(ICON_IMAGES.person);
		expect(iconUrl('group')).toBe(ICON_IMAGES.group);
	});

	it('is null without an icon, or for a key this build has no image for', () => {
		for (const key of [...UNKNOWN, null, undefined]) expect(iconUrl(key)).toBeNull();
	});
});

describe('iconCssUrl', () => {
	it("wraps the key's image", () => {
		expect(iconCssUrl('person')).toBe(`url("${ICON_IMAGES.person}")`);
	});

	it('is null when there is no image', () => {
		for (const key of [...UNKNOWN, null, undefined]) expect(iconCssUrl(key)).toBeNull();
	});
});

describe('iconInitial', () => {
	it('is the first letter, in capitals', () => {
		expect(iconInitial('Chess')).toBe('C');
		expect(iconInitial('  tennis')).toBe('T');
		expect(iconInitial('ёлка')).toBe('Ё');
	});

	it('keeps a character outside the basic plane whole', () => {
		expect(iconInitial('🏓 Club')).toBe('🏓');
	});

	it('has a placeholder for a blank name', () => {
		expect(iconInitial('')).toBe('?');
		expect(iconInitial('   ')).toBe('?');
	});
});
