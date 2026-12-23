// frontend/src/pages/index.tsx
'use client'
import * as React from 'react';
import { Box, Card, CardContent, Chip, Grid, Stack, Typography } from '@mui/material';
import {
  Cases, BugReport, DataObject, FolderCopy,
} from '@mui/icons-material';
import { useSessionStorageState, PageContainer } from '@toolpad/core';
import { useNavigate } from 'react-router';
import { caseAPI, iocAPI, yaraAPI, sourceAPI } from '../components/api/api';

interface StatCardProps {
  label: string;
  value: number | string;
  icon: React.ReactNode;
  hint?: string;
  onClick?: () => void;
}

function StatCard({ label, value, icon, hint, onClick }: StatCardProps) {
  return (
    <Card
      variant="outlined"
      onClick={onClick}
      sx={{
        height: '100%',
        cursor: onClick ? 'pointer' : 'default',
        '&:hover': onClick ? { borderColor: 'primary.main' } : undefined,
      }}
    >
      <CardContent>
        <Stack direction="row" spacing={1.5} alignItems="center" mb={1}>
          {icon}
          <Typography variant="overline" color="text.secondary">{label}</Typography>
        </Stack>
        <Typography variant="h4" sx={{ fontWeight: 600 }}>{value}</Typography>
        {hint && (
          <Typography variant="caption" color="text.secondary">{hint}</Typography>
        )}
      </CardContent>
    </Card>
  );
}

function parse<T>(raw: string | null | undefined, fallback: T): T {
  try { return JSON.parse(raw || 'null') ?? fallback } catch { return fallback }
}

export default function DashboardPage() {
  const [listCas, setListCas] = useSessionStorageState('listeCas', '[]')
  const [listIocType, setListIocType] = useSessionStorageState('listioctype', '[]')
  const [listYaraRules, setListYaraRules] = useSessionStorageState('listyararules', '[]')
  // RELIABILITY (#10): listsources was only written by the Sources page, so
  // landing directly on '/' showed stale counters. Refetch at mount.
  const [listSources, setListSources] = useSessionStorageState('listsources', '[]')
  const [currentCas] = useSessionStorageState('cas', '')
  const [error, setError] = React.useState<string | null>(null)
  const navigate = useNavigate()

  React.useEffect(() => {
    let cancelled = false
    const fetchData = async () => {
      try {
        const res = await caseAPI.getCases()
        if (!cancelled) setListCas(JSON.stringify(res.data))
      } catch (e) {
        console.error("Error when getting the list of case", e)
        if (!cancelled) setError("Could not load the list of cases.")
      }
    }
    fetchData()
    return () => { cancelled = true }
  }, [])

  React.useEffect(() => {
    let cancelled = false
    sourceAPI.getSources().then((res: any) => {
      if (!cancelled) setListSources(JSON.stringify(res.data))
    }).catch((e: any) => {
      console.error("Error when getting the list of sources:", e)
    })
    return () => { cancelled = true }
  }, [])

  React.useEffect(() => {
    let cancelled = false
    const fetchData = async () => {
      try {
        const res = await iocAPI.getIOCtypes()
        if (!cancelled) setListIocType(JSON.stringify(res.data))
      } catch (e) {
        console.error("Error when getting the list of IOC Type:", e)
      }
    }
    fetchData()
    return () => { cancelled = true }
  }, [])

  React.useEffect(() => {
    let cancelled = false
    const fetchData = async () => {
      try {
        const res = await yaraAPI.getYaraRules()
        // BACKEND CONTRACT: pagination envelope {total, offset, limit, rows}.
        if (!cancelled) setListYaraRules(JSON.stringify(res.data?.rows ?? []))
      } catch (e) {
        console.error("Error when getting the list of yara rule:", e)
      }
    }
    fetchData()
    return () => { cancelled = true }
  }, [])

  const cases = parse<any[]>(listCas, [])
  const iocTypes = parse<any[]>(listIocType, [])
  const yaraRules = parse<any[]>(listYaraRules, [])
  const sources = parse<any[]>(listSources, [])
  const selectedCase = parse<any>(currentCas, null)

  return (
    <PageContainer>
      <Stack spacing={2}>
        <Box>
          <Typography variant="h5" sx={{ fontWeight: 600 }}>Overview</Typography>
          <Typography variant="body2" color="text.secondary">
            Select a case, then add its evidence source to start the analysis.
          </Typography>
        </Box>

        {error && (
          <Typography variant="body2" color="error">{error}</Typography>
        )}

        <Grid container spacing={2}>
          <Grid size={{ xs: 12, sm: 6, md: 3 }}>
            <StatCard label="Cases" value={cases.length} icon={<Cases color="primary" />}
              hint="Investigations" onClick={() => navigate('/case')} />
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 3 }}>
            <StatCard label="Sources" value={sources.length} icon={<FolderCopy color="primary" />}
              hint={selectedCase ? `in ${selectedCase.case_name}` : 'Selected case explicitly'}
              onClick={() => navigate('/source')} />
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 3 }}>
            <StatCard label="IOC types" value={iocTypes.length} icon={<BugReport color="primary" />}
              hint="Catalogue" onClick={() => navigate('/ioc')} />
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 3 }}>
            <StatCard label="YARA rules" value={yaraRules.length} icon={<DataObject color="primary" />}
              hint="Available rules" onClick={() => navigate('/yara')} />
          </Grid>
        </Grid>

        <Grid container spacing={2}>
          <Grid size={{ xs: 12, md: 6 }}>
            <Card variant="outlined" sx={{ height: '100%' }}>
              <CardContent>
                <Typography variant="overline" color="text.secondary">Selected case</Typography>
                {selectedCase ? (
                  <Stack direction="row" spacing={1} alignItems="center" sx={{ mt: 1 }}>
                    <Typography variant="h6" sx={{ fontWeight: 600 }}>
                      {selectedCase.case_name}
                    </Typography>
                    <Chip size="small" label={selectedCase.id_case} />
                  </Stack>
                ) : (
                  <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
                    No case selected. Go to <b>Case</b> to pick one.
                  </Typography>
                )}
              </CardContent>
            </Card>
          </Grid>
          <Grid size={{ xs: 12, md: 6 }}>
            <Card variant="outlined" sx={{ height: '100%' }}>
              <CardContent>
                <Typography variant="overline" color="text.secondary">Workflow</Typography>
                <Stack spacing={0.5} sx={{ mt: 1 }}>
                  <Typography variant="body2">1. Select a case (Case page).</Typography>
                  <Typography variant="body2">2. Add evidence to the case (Sources page).</Typography>
                  <Typography variant="body2">3. Run plugins, YARA or build the timeline (Artefacts / YARA / Timeline).</Typography>
                  <Typography variant="body2">4. Triage results, track IOCs, export in STIX 2.1.</Typography>
                </Stack>
              </CardContent>
            </Card>
          </Grid>
        </Grid>
      </Stack>
    </PageContainer>
  )
}
