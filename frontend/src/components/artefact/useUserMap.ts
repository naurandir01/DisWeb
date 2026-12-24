// frontend/src/components/artefact/useUserMap.ts
'use client'
import * as React from 'react';
import { artefactAPI } from '../api/api';

/**
 * Resolve Windows SIDs to human-readable account names for one source.
 *
 * The mapping comes from the `users` plugin records (auto-launched at
 * ingestion) via GET /api/sources/<id>/users/map → {sid: name}. Unknown
 * SIDs (local accounts deleted before acquisition, machine accounts on
 * another image…) fall back to the raw SID, which stays forensic-accurate.
 *
 * Usage in a datagrid cell:  renderSid(map, value)
 *   -> "john.doe" or "S-1-5-21-…-1001" when unresolved.
 */

// Module-level cache: one fetch per source per page load, shared across
// every component that renders SIDs (grids, detail panels). Failed fetches
// are NOT cached: a transient error (or the `users` plugin finishing after
// the first fetch) must allow a retry on the next mount instead of sticking
// to an empty map for the whole page load.
const cache = new Map<string, Record<string, string>>()
const inflight = new Map<string, Promise<Record<string, string>>>()

export function useUserMap(idSource: string | undefined | null) {
    const [map, setMap] = React.useState<Record<string, string>>(() =>
        idSource ? cache.get(idSource) ?? {} : {})

    React.useEffect(() => {
        if (!idSource) return
        const cached = cache.get(idSource)
        if (cached) { setMap(cached); return }
        let cancelled = false
        const p = inflight.get(idSource) ?? artefactAPI.getUserMap(idSource)
            .then(res => {
                const m = res.data ?? {}
                cache.set(idSource, m)
                return m
            })
            .catch(() => {
                // Graceful degradation: no users record yet -> raw SIDs.
                // Do NOT cache the failure: drop the inflight entry so a
                // later mount retries (users plugin may have finished since).
                inflight.delete(idSource)
                const empty: Record<string, string> = {}
                return empty
            })
        inflight.set(idSource, p as Promise<Record<string, string>>)
        p.then((m: Record<string, string>) => { if (!cancelled) setMap(m) })
        return () => { cancelled = true }
    }, [idSource])

    return map
}

const knownSubstituted: Record<string, string> = {
    'S-1-0-0': 'NOBODY',
    'S-1-1-0': 'Everyone',
    'S-1-5-18': 'SYSTEM',
    'S-1-5-19': 'LOCAL SERVICE',
    'S-1-5-20': 'NETWORK SERVICE',
}

/** Render a value: replaces any embedded SID by the account name. */
export function renderSid(
    map: Record<string, string>,
    value: unknown,
): string {
    if (value == null) return ''
    const text = String(value)
    if (!/(^|[^A-Za-z0-9])S-1-\d+-\d+/.test(text)) return text
    return text.replace(
        /\bS-1-\d+(?:-\d+)+\b/g,
        (sid) => map[sid] ?? knownSubstituted[sid] ?? sid,
    )
}
