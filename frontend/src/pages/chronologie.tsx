// frontend/src/pages/chronologie.tsx
'use client'
import * as React from 'react';
import ChronologieDataGrid from '../components/chronologie/chronologieDataGrid';
import { Alert, Chip, Grid, MenuItem, Stack, TextField, Typography } from '@mui/material';
import { FilterAltOff } from '@mui/icons-material';
import { useSessionStorageState } from '@toolpad/core';
import ChronologieGraph from '../components/chronologie/chronologieGraph';
import { PageContainer } from '@toolpad/core';
import ErrorBoundary from '../components/errorboundary';

export default function Chronologie(){
    const [currentTimeStampGlobal, setCurrentTimeStampGlobal] = React.useState<string>('')
    // FEATURE (source filter): the selected source filters BOTH the
    // aggregates chart (?source= on the SQL endpoints) and the events
    // grid (source = '...' in the Meilisearch filter). Held here so
    // both children stay in sync with one selector.
    const [selectedSource, setSelectedSource] = React.useState<string>('')
    const [listSources] = useSessionStorageState('listsources','[]')

    const sources: any[] = React.useMemo(() => {
        try { return JSON.parse(listSources || '[]') } catch { return [] }
    }, [listSources])

    const clearSource = () => setSelectedSource('')

    return(
        <div style={{flex: 0, border: 0}} className='Chronologie'>
            <PageContainer>
                <Stack sx={{ mb: 1 }} spacing={1}>
                    <Typography variant="caption" color="text.secondary">
                        Click a bar to drill down (years → months → days → hours → minutes);
                        the grid below follows the selected period.
                    </Typography>
                    <Stack direction="row" spacing={1.5} alignItems="center" useFlexGap flexWrap="wrap">
                        <TextField
                            select
                            size="small"
                            label="Source"
                            sx={{ minWidth: 240 }}
                            value={selectedSource}
                            onChange={(e) => setSelectedSource(e.target.value)}
                        >
                            <MenuItem value="">All sources</MenuItem>
                            {sources.map((s: any) => (
                                <MenuItem key={s.id_source} value={s.id_source}>
                                    {s.source_name}
                                </MenuItem>
                            ))}
                        </TextField>
                        {selectedSource && (
                            <Chip
                                size="small" color="primary"
                                label={(sources.find((s: any) => s.id_source === selectedSource)?.source_name ?? 'source')}
                                onDelete={clearSource}
                                deleteIcon={<FilterAltOff/>}
                            />
                        )}
                    </Stack>
                </Stack>
                <Grid container spacing={2}>
                    <Grid size={12}>
                        <ChronologieGraph
                            setTimeStampGlobal={setCurrentTimeStampGlobal}
                            selectedSource={selectedSource}
                        />
                    </Grid>
                    <Grid size={12}>
                        <ErrorBoundary>
                            <ChronologieDataGrid
                                currentTimeStampGlobal={currentTimeStampGlobal}
                                onClearTimeStampGlobal={() => setCurrentTimeStampGlobal('')}
                                selectedSource={selectedSource}
                            />
                        </ErrorBoundary>
                    </Grid>
                </Grid>
            </PageContainer>
        </div>
    )
}
