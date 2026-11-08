/**
 * The bundled image for each icon key the API gives games and queues (`icon` in `GameOut` and
 * `QueueOut`). The keys are the choices of `Icon` in matchmaking/models.py: add a key there and
 * here together. A key this build doesn't know, or `null`, has no image.
 *
 * The images are white on a transparent background. Drawn as a CSS mask over `currentColor`,
 * they take the text colour in both themes.
 */
import group from '#lib/assets/icons/group.svg';
import person from '#lib/assets/icons/person.svg';
import pingPong from '#lib/assets/icons/ping_pong.png';

export const ICON_IMAGES = {
	ping_pong: pingPong,
	person,
	group
} as const satisfies Record<string, string>;

export type IconKey = keyof typeof ICON_IMAGES;

export function isIconKey(key: string | null | undefined): key is IconKey {
	return key != null && Object.hasOwn(ICON_IMAGES, key);
}

/** The URL of the image for `key`, or `null` without one. */
export function iconUrl(key: string | null | undefined): string | null {
	return isIconKey(key) ? ICON_IMAGES[key] : null;
}

/** The image for `key` as a CSS `url()`, for a mask, or `null` without one. */
export function iconCssUrl(key: string | null | undefined): string | null {
	const url = iconUrl(key);
	return url && `url("${url}")`;
}

/** The letter for the tile of a game without an image. */
export function iconInitial(name: string): string {
	const [first = '?'] = name.trim();
	return first.toUpperCase();
}
