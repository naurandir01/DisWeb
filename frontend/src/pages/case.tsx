// frontend/src/pages/case.tsx
'use client'
import * as React from 'react';
import { Alert, Box, Card, CardHeader, Chip, Grid, Stack, Typography } from '@mui/material';
import { DataGrid, GridActionsCellItem, GridColDef, GridRowId } from '@mui/x-data-grid';
import { Delete, Settings, IosShare, OpenInNew, Verified } from '@mui/icons-material';
import { Tooltip, CardContent } from '@mui/material';
import { useSessionStorageState, useNotifications, useDialogs, PageContainer } from '@toolpad/core';
import { useNavigate } from 'react-router';
import CustomToolBar from '../components/case/customtoolbarcase'
import MeiliSettingsDialog from '../components/case/meilisettings';
import StixExportDialog from '../components/case/stixexport';
import { FaLinux, FaWindows, FaApple } from 'react-icons/fa';
import { caseAPI } from '../components/api/api';
import useIsAdmin from '../components/api/useIsAdmin';
import { ResizableArea } from '../components/ui/resizablearea';

export default function CasPage() {
  const [isLoading, setIsLoading] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [meiliDialogId, setMeiliDialogId] = React.useState<GridRowId | null>(null)
  const [stixExportId, setStixExportId] = React.useState<GridRowId | null>(null)
  const [listCas, setListCas] = useSessionStorageState('listeCas', '[]')
  const [currentCas, setCurrentCas] = useSessionStorageState('cas', '')
  const [listSources, setListSources] = useSessionStorageState('listsources', '')
  const notifications = useNotifications()
  const dialogs = useDialogs()
  const [isAdmin] = useIsAdmin()
  const navigate = useNavigate()


  const cases: any[] = React.useMemo(() => {
    try { return JSON.parse(listCas || '[]') } catch { return [] }
  }, [listCas])

  const sources: any[] = React.useMemo(() => {
    try { return JSON.parse(listSources || '[]') } catch { return [] }
  }, [listSources])

  const currentCaseObj: any = React.useMemo(() => {
    try { return JSON.parse(currentCas || 'null') } catch { return null }
  }, [currentCas])

  /** Select ONE source and open its analysis view directly: the chosen
   *  source is stored in session so the artefacts page can focus it. */
  const openSource = React.useCallback((src: any) => {
    sessionStorage.setItem('selectedSource', JSON.stringify({
      id_source: src.id_source,
      source_name: src.source_name,
    }))
    navigate('/artefact')
  }, [navigate])

  const loadCases = React.useCallback(async () => {
    setIsLoading(true); setError(null)
    try {
      const res = await caseAPI.getCases()
      setListCas(JSON.stringify(res.data))
    } catch { setError('Failed to load cases.') }
    finally { setIsLoading(false) }
  }, [setListCas])

  React.useEffect(() => { loadCases() }, [loadCases])

  const case_colummn: GridColDef[] = [
    {
      field: 'case_name', headerName: 'Name', flex: 1,
      renderCell: (params: any) => (
        <Stack direction="row" spacing={1} alignItems="center">
          <Typography variant="body2" sx={{fontWeight: currentCaseObj?.id_case === params.row.id_case ? 700 : 400}}>
            {params.row.case_name}
          </Typography>
          {currentCaseObj?.id_case === params.row.id_case &&
            <Chip size="small" color="primary" label="Selected"/>}
        </Stack>
      ),
    },
    { field: 'case_description', headerName: 'Description', flex: 1,
      valueGetter: (_v, row: any) => row.case_description ?? '-' },
    {
      field: 'actions', type: 'actions', getActions: (params: any) => [
        // STIX export is read-only (ANALYST+ on the backend) — offered to all,
        // audited server-side; destructive actions stay admin-only
        <GridActionsCellItem
          icon={<IosShare/>} label='Export STIX'
          onClick={() => setStixExportId(params.id)} key={'stix-export-cas'}/>,
        // RBAC: backend refuses POST/DELETE on cases for non-admins —
        // hide the destructive action instead of letting it fail silently
        ...(isAdmin ? [
          <GridActionsCellItem
            icon={<Delete/>} label='Delete'
            onClick={deleteCas(params.id)} key={'delete-cas'}/>,
          <GridActionsCellItem
            icon={<Settings/>} label='Meili Settings'
            onClick={getMeiliIndexSettings(params.id)} key={'meili-settings-cas'}/>,
        ] : []),
      ],
    },
  ]

  const onSelectCas = (event: any) => {
    setCurrentCas(JSON.stringify(event.row))
    // Always reload sources (the stale-comparison
    // `currentCas !== event.id` mixed a stringified object with an id)
    caseAPI.getCaseSources(event.id).then(res => {
      setListSources(JSON.stringify(res.data))
    }).catch(() => {
      notifications.show('Failed to load the sources of this case', {autoHideDuration: 3000, severity: 'error'})
    })
    notifications.show('Case "' + event.row.case_name + '" selected', {autoHideDuration: 3000, severity: 'info'})
  }

  // FIX: deletion now confirmed (a case cascades to its evidence!) and
  // errors surfaced — the old .then() chain had no catch at all, so a
  // 403 (non-admin) or a 409 (case still has sources) disappeared silently.
  const deleteCas = React.useCallback(
    (id: GridRowId) => async () => {
      const confirmed = await dialogs.confirm(
        'Delete this case? All linked sources, artefacts and tasks are permanently destroyed. ' +
        'This action is traced in the audit trail and cannot be undone.',
        { title: 'Delete case', severity: 'warning', okText: 'Delete case', cancelText: 'Cancel' }
      )
      if (!confirmed) return
      try {
        await caseAPI.deleteCase(id)
        notifications.show('Case deleted', {autoHideDuration: 3000, severity: 'success'})
        // If the deleted case was selected, clear the session selection
        if (currentCaseObj?.id_case === id) {
          setCurrentCas('')
          setListSources('[]')
        }
        loadCases()
      } catch (e: any) {
        if (e?.response?.status === 403) {
          notifications.show('Only administrators can delete cases', {autoHideDuration: 4000, severity: 'warning'})
        } else if (e?.response?.status === 409) {
          // Backend now lists exactly what still protects the case
          notifications.show(
            e?.response?.data?.detail
              ?? 'Cannot delete: the case still has linked evidence',
            {autoHideDuration: 6000, severity: 'error'})
        } else {
          notifications.show('Failed to delete the case', {autoHideDuration: 3000, severity: 'error'})
        }
      }
    },
    [dialogs, notifications, loadCases, currentCaseObj, setCurrentCas, setListSources]
  )

  // FIX: real structured dialog (was console.log, then a raw JSON alert)
  const getMeiliIndexSettings = React.useCallback(
    (id: GridRowId) => async () => {
      setMeiliDialogId(id)
    }, []
  )

  return (
      <div style={{flex:0, border:0}} className='cases'>
        <PageContainer slots={{header: CustomToolBar}}>
          {error && <Alert severity="error" sx={{mb: 1}} onClose={() => setError(null)}>{error}</Alert>}
          {!isAdmin && (
            <Alert severity="info" sx={{mb: 1}}>
              You can browse cases and select one for analysis. Case creation and deletion are administrator-only.
            </Alert>
          )}
          <ResizableArea defaultHeight={window.innerHeight - 360} storageKey="grid-case-height"
                         ariaLabel="Resize the cases grid">
            <DataGrid
              columns={case_colummn}
              rows={cases}
              getRowId={(row: any) => row.id_case}
              onRowClick={onSelectCas}
              loading={isLoading}
              showToolbar
              slotProps={{ toolbar: { showQuickFilter: true } }}
              localeText={{ noRowsLabel: 'No case yet — create one to start an investigation' }}
              initialState={{ pagination: { paginationModel: { pageSize: 25 } } }}
            />
          </ResizableArea>
          {sources.length > 0 && (
            <Stack sx={{mt: 2}} spacing={1}>
              <Stack direction="row" spacing={1} alignItems="center">
                <Typography variant="subtitle2" sx={{fontWeight: 600}}>
                  Sources of “{currentCaseObj?.case_name ?? 'selected case'}”
                </Typography>
                <Chip size="small" variant="outlined" label={sources.length}/>
              </Stack>
              <Grid container rowSpacing={1} columnSpacing={{xs: 1, sm: 1.5, md: 2}}>
                {sources.map((src: any) => (
                  // FIX: missing key prop on the cards
                  <Grid size={{xs: 12, sm: 6, md: 4}} key={src.id_source ?? src.source_name}>
                    <Card
                      variant="outlined"
                      onClick={() => openSource(src)}
                      sx={{
                        cursor: 'pointer',
                        '&:hover': {borderColor: 'primary.main', bgcolor: 'action.hover'},
                      }}
                    >
                      <CardContent sx={{pb: '12px !important'}}>
                        <Stack direction="row" spacing={1.5} alignItems="center">
                          <Box sx={{flexShrink: 0, color: 'info.main', '& svg': {display: 'block'}}}>
                            {/* DARK MODE: palette-based OS color instead of hardcoded hex */}
                            {src.source_os === 'linux' && <FaLinux size={28} />}
                            {src.source_os === 'macos' && <span style={{color:'inherit'}}><FaApple size={28}/></span>}
                            {src.source_os !== 'linux' && src.source_os !== 'macos' &&
                              <FaWindows size={28} />}
                          </Box>
                          <Box sx={{minWidth: 0, flexGrow: 1}}>
                            <Typography variant="subtitle2" noWrap>
                              {src.source_name ?? src.source_path?.split('/').pop() ?? '(ingesting…)'}
                            </Typography>
                            <Stack direction="row" spacing={0.5} alignItems="center" useFlexGap>
                              {src.source_state === 'REGISTERING'
                                ? <Chip size="small" color="info" variant="outlined" label="Ingesting…"/>
                                : <>
                              {src.source_type &&
                                <Chip size="small" variant="outlined"
                                      label={String(src.source_type).toUpperCase()}/>}
                              {src.source_version &&
                                <Typography variant="caption" color="text.secondary" noWrap>
                                  {src.source_version}
                                </Typography>}
                                </>}
                            </Stack>
                          </Box>
                        </Stack>
                        {/* Evidence path — truncated middle, tooltip for the full path */}
                        <Tooltip title={src.source_path ?? ''}>
                          <Typography variant="caption" color="text.disabled" noWrap
                                      sx={{display: 'block', mt: 1}}>
                            {src.source_path ?? '—'}
                          </Typography>
                        </Tooltip>
                        {/* Integrity status: green check when verified, grey hint otherwise */}
                        {src.source_hash_sha256
                          ? (src.source_hash_verified_at
                              ? <Stack direction="row" spacing={0.5} alignItems="center" sx={{mt: 0.5}}>
                                  <Verified fontSize="inherit" color="success"
                                            sx={{fontSize: 14}}/>
                                  <Typography variant="caption" color="text.secondary">
                                    sha256 verified
                                  </Typography>
                                </Stack>
                              : <Stack direction="row" spacing={0.5} alignItems="center" sx={{mt: 0.5}}>
                                  <Typography variant="caption" color="text.disabled">
                                    sha256 recorded — not verified
                                  </Typography>
                                </Stack>)
                          : null}
                      </CardContent>
                    </Card>
                  </Grid>
                ))}
              </Grid>
            </Stack>
          )}
          {cases.length === 0 && !isLoading && !error && (
            <Box sx={{py: 4, textAlign: 'center'}}>
              <Typography color="text.secondary">
                Create your first case with the button above.
              </Typography>
            </Box>
          )}
          <MeiliSettingsDialog
            payload={{id: meiliDialogId}}
            open={meiliDialogId !== null}
            onClose={() => setMeiliDialogId(null)}
          />
          <StixExportDialog
            caseId={String(stixExportId ?? '')}
            caseName={cases.find(c => c.id_case === stixExportId)?.case_name ?? ''}
            open={stixExportId !== null}
            onClose={() => setStixExportId(null)}
          />
        </PageContainer>
      </div>
  );
}
