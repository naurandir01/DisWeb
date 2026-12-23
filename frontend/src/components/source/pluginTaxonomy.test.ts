// frontend/src/components/source/pluginTaxonomy.test.ts
// Vitest suite for plugin classification (pure functions, no MUI imports).
import { describe, it, expect } from 'vitest';
import {
    classifyPlugin, taxonomyFor, OTHER_CATEGORY,
    WINDOWS_TAXONOMY, LINUX_TAXONOMY,
} from './pluginTaxonomy';

describe('taxonomyFor', () => {
    it('switches on source_os', () => {
        expect(taxonomyFor('windows')).toBe(WINDOWS_TAXONOMY);
        expect(taxonomyFor('Windows')).toBe(WINDOWS_TAXONOMY);
        expect(taxonomyFor('linux')).toBe(LINUX_TAXONOMY);
        expect(taxonomyFor('macos')).toBeTruthy();
    });

    it('falls back to Windows for unknown/undefined os', () => {
        expect(taxonomyFor(undefined)).toBe(WINDOWS_TAXONOMY);
        expect(taxonomyFor('beos')).toBe(WINDOWS_TAXONOMY);
    });
});

describe('classifyPlugin', () => {
    it('matches by name regex first (option A)', () => {
        const cat = classifyPlugin({ name: 'registry.user_assist', doc: 'nonsense' }, WINDOWS_TAXONOMY);
        // name beats doc hints: whatever doc says, the name decides
        expect(cat).not.toBe(OTHER_CATEGORY.id);
    });

    it('uses doc hints when the name says nothing (refinement B)', () => {
        const cat = classifyPlugin(
            { name: 'obscure.plugin', doc: 'Extracts TCP sockets and network connections' },
            WINDOWS_TAXONOMY);
        expect(cat).toBe('network');
    });

    it('falls back to OTHER — plugins stay visible', () => {
        const cat = classifyPlugin({ name: 'zzz', doc: 'nothing matches here' }, WINDOWS_TAXONOMY);
        expect(cat).toBe(OTHER_CATEGORY.id);
        expect(classifyPlugin({ name: 'zzz' }, LINUX_TAXONOMY)).toBe(OTHER_CATEGORY.id);
    });

    it('tolerates missing doc', () => {
        expect(classifyPlugin({ name: 'zzz', doc: null }, WINDOWS_TAXONOMY))
            .toBe(OTHER_CATEGORY.id);
    });
});
