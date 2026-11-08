import { offline, type LiveSource } from './source.ts';

/** The app's push source. Server push (#25) replaces this one line. */
export const live: LiveSource = offline;
