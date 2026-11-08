export type Politeness = 'polite' | 'assertive';

export type Announcement = { id: number; text: string };

/** Enough for several messages in one tick; older ones have long been read out. */
const KEEP = 3;

/**
 * The messages behind `Announcer`. Each is a new element, so repeating a message reads it out
 * again, which replacing the text of a live region wouldn't.
 */
export class Announcements {
	polite = $state.raw<Announcement[]>([]);
	assertive = $state.raw<Announcement[]>([]);
	#nextId = 1;

	say(text: string, politeness: Politeness = 'polite') {
		this[politeness] = [...this[politeness], { id: this.#nextId++, text }].slice(-KEEP);
	}

	clear() {
		this.polite = [];
		this.assertive = [];
	}
}

export const announcements = new Announcements();

/** Tells screen readers about a change. Every live announcement in the app goes through here. */
export function announce(text: string, politeness: Politeness = 'polite') {
	announcements.say(text, politeness);
}
