// frontend/src/pages/artefact.tsx
'use client'
import { Accordion, AccordionDetails, AccordionSummary, Box, Chip, Grid, Stack, Tooltip, Typography } from '@mui/material';
import { PageContainer, useSessionStorageState } from '@toolpad/core';
import * as React from 'react';
import { FaLinux, FaWindows } from "react-icons/fa";
import { ExpandMore } from '@mui/icons-material';
import Artefact from '../components/artefact/artefact';
import ErrorBoundary from '../components/errorboundary';

export default function Artefacts(){
    const [listSources,setListSources] = useSessionStorageState('listsources','[]')
    // DEFENSIVE: sessionStorage value could be corrupted — a raw
    // JSON.parse here crashed the whole page render.
    const sources: any[] = React.useMemo(() => {
        try { return listSources ? JSON.parse(listSources) : [] } catch { return [] }
    }, [listSources]);

    // Focused source: set when arriving from a source card on the case page
    // (sessionStorage 'selectedSource'). Only its accordion starts expanded.
    const focusedId = React.useMemo(() => {
        try {
            const sel = JSON.parse(sessionStorage.getItem('selectedSource') || 'null')
            if (sel?.id_source) {
                sessionStorage.removeItem('selectedSource')   // one-shot: navigate, focus, forget
                return sel.id_source
            }
        } catch { /* corrupt value — ignore */ }
        return null
    }, [])

    const [expanded, setExpanded] = React.useState<string | false>(focusedId)
    const isOpen = (id: string) => expanded === id
    const toggle = (id: string) => setExpanded(e => (e === id ? false : id))

    return(
        <div style={{flex:0,border:0}} className='Artefact'>
            <PageContainer>
                <Grid container spacing={1} direction={'column'}>
                {
                    sources.map((src: any)=>{
                        const isWindows = src.source_os === 'windows';
                        const srcId = src.id_source ?? src.source_name
                        return(
                            <Grid key={'grid-'+src.source_name} size={12} >
                                <Accordion
                                    expanded={isOpen(srcId)}
                                    onChange={() => toggle(srcId)}
                                >
                                    <AccordionSummary expandIcon={<ExpandMore/>} sx={{alignItems:'center'}}>
                                        <Stack direction="row" spacing={1.5} alignItems="center" sx={{ml:0.5}}>
                                            {/* OS icon without button semantics (was a
                                                <Button> used as an accordion title:
                                                confusing hover/focus behaviour) */}
                                            {isWindows
                                                ? <Tooltip title="Windows source"><FaWindows size={26}/></Tooltip>
                                                : <Tooltip title="Linux source"><FaLinux size={26}/></Tooltip>}
                                            <Typography variant="subtitle1" sx={{fontWeight:500}}>
                                                {src.source_name}
                                            </Typography>
                                            {src.source_type && (
                                                <Chip label={String(src.source_type).toUpperCase()} size="small" variant="outlined"/>
                                            )}
                                            {Array.isArray(src.source_plugins) && (
                                                <Chip
                                                    size="small"
                                                    label={`${src.source_plugins.length} plugins`}
                                                    color="primary"
                                                    variant="outlined"
                                                />
                                            )}
                                            {src.source_version && (
                                                <Tooltip title="Image version">
                                                    <Chip size="small" label={`v${src.source_version}`} variant="outlined"/>
                                                </Tooltip>
                                            )}
                                        </Stack>
                                    </AccordionSummary>
                                    <AccordionDetails>
                                        {/* Each source's artefact panel is
                                        independently error-bounded: a bad
                                        payload kills one accordion, not the page. */}
                                        <ErrorBoundary>
                                            <Artefact source={src}/>
                                        </ErrorBoundary>
                                    </AccordionDetails>
                                </Accordion>
                            </Grid>
                        )
                    })
                }
                {
                    sources.length === 0 && (
                        <Grid size={12}>
                            <Box sx={{py:6, textAlign:'center'}}>
                                <Typography color="text.secondary">
                                    No source available. Add a source to a case first.
                                </Typography>
                            </Box>
                        </Grid>
                    )
                }
                </Grid>
            </PageContainer>

        </div>
    )
}
