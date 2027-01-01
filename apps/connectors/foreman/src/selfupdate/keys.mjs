// @ts-check
/**
 * The public keys that may sign an update of Foreman (APP-4a, metorite_forge.md §22.5).
 *
 * Each value is the 32 raw bytes of an Ed25519 public key, as 64 small hex characters. The list holds at most two:
 * the key of the release and the spare key of the owner. It ships EMPTY, and an empty list turns updates off.
 * These keys sign no other product. This file never holds a private key.
 *
 * Fence: tests/unit/test_foreman_release.py.
 * @type {readonly string[]}
 */
export const UPDATE_KEYS = Object.freeze([]);
