'use client'
import { Grid } from '@mui/material';
import * as React from 'react';
import IocTypes from '../components/parametre/ioctype';
import YaraRules from '../components/parametre/yararules';
import HayabusaRules from '../components/parametre/hayabusarules';
import CapaRules from '../components/parametre/caparules';
import IntegritySettingsPanel from '../components/parametre/integritysettings';
import { PageContainer } from '@toolpad/core';

export default function Parametres(props: any){
    return(
        <div style={{flex:0,border:0}} className='Parametres'>
            <PageContainer>
                <Grid container spacing={2}>
                    <Grid size={12}>
                        <IntegritySettingsPanel/>
                    </Grid>
                    <Grid size={12}>
                        <IocTypes/>
                    </Grid>
                    <Grid size={12}>
                        <YaraRules/>
                    </Grid>
                    <Grid size={12}>
                        <HayabusaRules/>
                    </Grid>
                    <Grid size={12}>
                        <CapaRules/>
                    </Grid>
                    {/* STUB PURGE: IrisWeb/OpenCti panels removed — the
                    backend views were unrouted 501 stubs. Re-add here
                    alongside real connectors when they land. */}
                </Grid>
            </PageContainer>

        </div>
       
    )
}