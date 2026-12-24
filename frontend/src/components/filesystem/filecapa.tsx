// frontend/src/components/filesystem/filecapa.tsx
/**
 * CAPA static-analysis viewer for one file (per-file view).
 *
 * Styled after capa-explorer-web: grouped by namespace (collapsible),
 * filterable, ATT&CK / MBC chips, match locations per rule.
 *
 * Data source: GET /sources/<id>/capa/results?file_path=<path>
 * (Meili docs written by task.tasks.source_capa, one per matched rule).
 */
'use client'
import * as React from 'react';
import {
  Alert, Box, Button, Card, Chip, CircularProgress, IconButton, Link,
  Stack, TextField, Tooltip, Typography,
} from '@mui/material';
import ExpandMoreIcon from '@mui/icons-material/ExpandMore';
import ExpandLessIcon from '@mui/icons-material/ExpandLess';
import PsychologyIcon from '@mui/icons-material/Psychology';
import { taskAPI } from '../api/api';
import { useNotifications } from '@toolpad/core';

const CAPA_EXT = ['exe', 'dll', 'sys', 'scr', 'ocx', 'cpl', 'efi', 'so', 'elf', 'bin'];

type AttackEntry = {
  parts?: string[];      // [tactic, technique, subtechnique]
  tactic?: string;
  technique?: string;
  subtechnique?: string;
  id?: string;           // T1056.001
};
type MbcEntry = {
  parts?: string[];      // [objective, behavior, method]
  objective?: string;
  behavior?: string;
  method?: string;
  id?: string;           // C0045, E1082
};

type CapaDoc = {
  id: string;
  rule_name: string;
  namespace: string;
  attck: (AttackEntry | string)[];
  mbc: (MbcEntry | string)[];
  scope: string;
  filename: string;
  sha256: string;
  match_count: number;
  matches_sample: string[];
  authors: string;
  lib: boolean;
};

const ATTACK_URL = (tid: string) =>
  tid ? `https://attack.mitre.org/techniques/${tid.replace('.', '/')}/` : null;

/** ATT&CK doc entry -> { id, path (Tactic::Technique::Subtechnique), url } */
const attackInfo = (e: AttackEntry | string) => {
  if (typeof e === 'string') {
    const tid = e.match(/T\d{4}(?:\.\d{3})?/)?.[0] ?? '';
    return { id: tid, path: e.split('::')[0].trim(), url: ATTACK_URL(tid) };
  }
  const path = (e.parts ?? []).filter(Boolean).join(' :: ');
  const id = e.id ?? '';
  return { id, path: path || id, url: ATTACK_URL(id) };
};

/** MBC doc entry -> { id, path (Objective::Behavior[::Method]) } */
const mbcInfo = (e: MbcEntry | string) => {
  if (typeof e === 'string') {
    const mid = e.match(/[CE]\d{4}/)?.[0] ?? '';
    return { id: mid, path: e.split('::')[0].trim(), url: null as string | null };
  }
  const path = (e.parts ?? []).filter(Boolean).join(' :: ');
  const id = e.id ?? '';
  return { id, path: path || id, url: null as string | null };
};

/** capa match samples are python-ish dict strings — show the address(es) */
const fmtMatch = (s: string) => {
  const m = s.match(/0x[0-9a-fA-F]+/g);
  return m && m.length ? m.join(', ') : s.slice(0, 120);
};

export default function FileCapa(props: any) {
  const { id_source, file } = props;
  const file_path: string = file?.path ?? '';
  const fileExtension = (file_path.split('.').pop() ?? '').toLowerCase();
  const canRun = CAPA_EXT.includes(fileExtension);

  const notification = useNotifications();
  const [rows, setRows] = React.useState<CapaDoc[]>([]);
  const [total, setTotal] = React.useState(0);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);
  const [query, setQuery] = React.useState('');
  const [busy, setBusy] = React.useState(false);
  // collapsed namespaces (default: all expanded)
  const [collapsed, setCollapsed] = React.useState<Record<string, boolean>>({});

  const load = React.useCallback(() => {
    if (!id_source || !file_path) return;
    taskAPI.capaResults(id_source, { file_path, limit: 1000 })
      .then((res: any) => {
        setRows(res.data?.hits ?? []);
        setTotal(res.data?.total ?? 0);
        setError(null);
      })
      .catch(() => setError('Failed to load CAPA results.'))
      .finally(() => setLoading(false));
  }, [id_source, file_path]);

  React.useEffect(() => {
    setLoading(true);
    setRows([]);
    setTotal(0);
    load();
    // A capa run takes minutes — re-poll while the tab is open (max 30 polls).
    let ticks = 0;
    const id = window.setInterval(() => {
      if (++ticks > 30) { window.clearInterval(id); return; }
      load();
    }, 10000);
    return () => window.clearInterval(id);
  }, [load]);

  const launch = () => {
    setBusy(true);
    taskAPI.launchCapa(id_source, file_path)
      .then((res: any) => notification.show(res.data?.detail ?? 'CAPA analysis started',
        { severity: 'info', autoHideDuration: 4000 }))
      .catch((e: any) => notification.show(e?.response?.data?.detail ?? 'CAPA launch failed',
        { severity: 'error', autoHideDuration: 6000 }))
      .finally(() => setBusy(false));
  };

  const q = query.trim().toLowerCase();
  const filtered = q
    ? rows.filter((r) =>
        r.rule_name.toLowerCase().includes(q) ||
        (r.namespace ?? '').toLowerCase().includes(q) ||
        (r.attck ?? []).some((a) => JSON.stringify(a).toLowerCase().includes(q)) ||
        (r.mbc ?? []).some((m) => JSON.stringify(m).toLowerCase().includes(q)))
    : rows;

  // group by namespace, namespaces sorted (non-empty first)
  const groups = React.useMemo(() => {
    const map = new Map<string, CapaDoc[]>();
    for (const r of filtered) {
      const ns = r.namespace || '(no namespace)';
      if (!map.has(ns)) map.set(ns, []);
      map.get(ns)!.push(r);
    }
    return [...map.entries()].sort((a, b) => a[0].localeCompare(b[0]));
  }, [filtered]);

  const sample = rows[0];

  if (!file_path) return null;

  return (
    <Card sx={{ p: 2 }}>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1} alignItems={{ sm: 'center' }} sx={{ mb: 2 }}>
        <PsychologyIcon color="primary" />
        <Typography variant="subtitle2" sx={{ flex: 1 }}>
          CAPA capabilities
        </Typography>
        <TextField
          size="small" placeholder="Filter rules, namespaces, ATT&CK…"
          value={query} onChange={(e) => setQuery(e.target.value)}
          sx={{ minWidth: 240 }}
        />
        {canRun && (
          <Button size="small" variant="outlined" startIcon={<PsychologyIcon />}
                  disabled={busy} onClick={launch}>
            {busy ? 'Starting…' : 'Analyze with CAPA'}
          </Button>
        )}
      </Stack>

      {error && <Alert severity="error" sx={{ mb: 1 }}>{error}</Alert>}

      {loading ? (
        <Box sx={{ display: 'flex', justifyContent: 'center', py: 6 }}><CircularProgress /></Box>
      ) : rows.length === 0 ? (
        <Box sx={{ py: 5, textAlign: 'center' }}>
          <Typography color="text.secondary">
            No CAPA results for this file yet.
            {canRun ? ' Run “Analyze with CAPA” to analyse it.' : ' CAPA only analyses executable binaries.'}
          </Typography>
        </Box>
      ) : (
        <>
          <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" sx={{ mb: 1.5 }}>
            <Chip size="small" label={`${filtered.length} / ${total} rules`} variant="outlined" />
            {sample?.scope && <Chip size="small" label={`scope: ${sample.scope}`} />}
            {sample?.sha256 && (
              <Tooltip title={sample.sha256}>
                <Typography variant="caption" sx={{ fontFamily: 'monospace' }}>
                  sha256:{sample.sha256.slice(0, 12)}…
                </Typography>
              </Tooltip>
            )}
          </Stack>

          {groups.map(([ns, list]) => {
            const isCollapsed = !!collapsed[ns];
            return (
              <Box key={ns} sx={{ mb: 1.5 }}>
                <Stack direction="row" spacing={1} alignItems="center"
                       sx={{ cursor: 'pointer', mb: 0.5, pl: 0.5,
                             borderBottom: 1, borderColor: 'divider', pb: 0.5 }}
                       onClick={() => setCollapsed((c) => ({ ...c, [ns]: !c[ns] }))}>
                  <IconButton size="small">
                    {isCollapsed ? <ExpandMoreIcon fontSize="small" /> : <ExpandLessIcon fontSize="small" />}
                  </IconButton>
                  <Typography variant="body2" sx={{ fontWeight: 'bold', fontFamily: 'monospace' }}>
                    {ns}
                  </Typography>
                  <Chip size="small" label={list.length} />
                </Stack>

                {!isCollapsed && list.map((r) => (
                  <Box key={r.id} sx={{ pl: 4, pr: 1, py: 1, borderBottom: 1, borderColor: 'divider' }}>
                    <Typography variant="body2" sx={{ fontFamily: 'monospace' }}>
                      {r.rule_name}
                      {r.lib && <Chip size="small" label="lib" sx={{ ml: 1 }} />}
                    </Typography>

                    {(r.attck?.length > 0 || r.mbc?.length > 0) && (
                      <Stack direction="row" spacing={0.5} flexWrap="wrap" sx={{ mt: 0.5 }}>
                        {(r.attck ?? []).map((a) => {
                          const { id, path, url } = attackInfo(a);
                          const chip = (
                            <Chip size="small" color="warning" variant="outlined" label={id || path} />
                          );
                          return (
                            <Tooltip key={`${id}-${path}`} title={`ATT&CK: ${path}${id ? ` [${id}]` : ''}`}>
                              {url ? (
                                <a href={url} target="_blank" rel="noreferrer"
                                   style={{ textDecoration: 'none' }}>{chip}</a>
                              ) : chip}
                            </Tooltip>
                          );
                        })}
                        {(r.mbc ?? []).map((m) => {
                          const { id, path } = mbcInfo(m);
                          return (
                            <Tooltip key={`${id}-${path}`} title={`MBC: ${path}${id ? ` [${id}]` : ''}`}>
                              <Chip size="small" color="info" variant="outlined" label={id || path} />
                            </Tooltip>
                          );
                        })}
                      </Stack>
                    )}

                    {r.matches_sample?.length > 0 && (
                      <Box sx={{ mt: 0.5, pl: 1, borderLeft: 2, borderColor: 'divider' }}>
                        <Typography variant="caption" color="text.secondary">
                          {r.match_count} match{r.match_count > 1 ? 'es' : ''}
                        </Typography>
                        {r.matches_sample.slice(0, 5).map((m, i) => (
                          <Typography key={i} variant="caption" sx={{ display: 'block', fontFamily: 'monospace' }}>
                            {fmtMatch(m)}
                          </Typography>
                        ))}
                        {r.match_count > 5 && (
                          <Typography variant="caption" color="text.secondary">
                            … {r.match_count - 5} more
                          </Typography>
                        )}
                      </Box>
                    )}
                  </Box>
                ))}
              </Box>
            );
          })}
        </>
      )}
    </Card>
  );
}
