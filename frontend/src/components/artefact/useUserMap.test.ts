// frontend/src/components/artefact/useUserMap.test.ts
// Vitest suite for the pure SID-substitution logic of useUserMap.ts.
import { describe, it, expect } from 'vitest';
import { renderSid } from './useUserMap';

const MAP = {
    'S-1-5-21-1-2-3-1001': 'alice',
    'S-1-5-21-1-2-3-1002': 'bob',
};

describe('renderSid', () => {
    it('returns non-SID values untouched', () => {
        expect(renderSid(MAP, 'plain text')).toBe('plain text');
        expect(renderSid(MAP, 42)).toBe('42');
        expect(renderSid(MAP, '')).toBe('');
        expect(renderSid(MAP, null)).toBe('');
        expect(renderSid(MAP, undefined)).toBe('');
    });

    it('maps a bare known SID', () => {
        expect(renderSid(MAP, 'S-1-5-21-1-2-3-1001')).toBe('alice');
    });

    it('falls back to the raw SID when unknown', () => {
        expect(renderSid(MAP, 'S-1-5-21-9-9-9-9999')).toBe('S-1-5-21-9-9-9-9999');
    });

    it('uses the well-known-account table', () => {
        expect(renderSid({}, 'S-1-5-18')).toBe('SYSTEM');
        expect(renderSid({}, 'S-1-1-0')).toBe('Everyone');
        expect(renderSid({}, 'S-1-0-0')).toBe('NOBODY');
        expect(renderSid({}, 'S-1-5-19')).toBe('LOCAL SERVICE');
        expect(renderSid({}, 'S-1-5-20')).toBe('NETWORK SERVICE');
    });

    it('substitutes SIDs embedded in longer strings (details fields)', () => {
        const details = 'Logon for S-1-5-21-1-2-3-1001 on WORKSTATION, group S-1-1-0 active';
        expect(renderSid(MAP, details)).toBe(
            'Logon for alice on WORKSTATION, group Everyone active');
    });

    it('does not mangle SIDs followed by trailing digits (key suffix like -500)', () => {
        // The regex requires a word boundary, so S-1-...-1001-500 is not
        // partially replaced by -1001's mapping.
        const v = 'S-1-5-21-1-2-3-1001-500';
        expect(renderSid(MAP, v)).toBe(v);
    });

    it('handles the "Administrator-500" RID convention untouched', () => {
        const v = 'User S-1-5-21-1-2-3-1001 (rid 500)';
        expect(renderSid(MAP, v)).toBe('User alice (rid 500)');
    });
});
