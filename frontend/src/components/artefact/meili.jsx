import * as React from 'react';
import { InstantSearch, SearchBox, InfiniteHits,RefinementList,Pagination } from 'react-instantsearch';
import searchClient from '../api/meili';
// DARK MODE: the stock algolia theme hardcodes light backgrounds/text
// which blinds out in dark mode; we override the core surfaces below to
// inherit the MUI palette instead.
import 'instantsearch.css/themes/algolia.css';

const themeOverrides = `
.ais-SearchBox-input, .ais-Panel, .ais-InfiniteHits, .ais-Pagination {
    background: inherit;
    color: inherit;
}
.ais-SearchBox-submitIcon, .ais-SearchBox-resetIcon { fill: currentColor; }
.ais-Highlight-highlighted, .ais-Snippet-highlighted { background-color: rgba(127,127,127,.25); color: inherit; }
`;



export default function Meili() {
    return (
        <div>
        <style>{themeOverrides}</style>
        <InstantSearch indexName="artefacts" searchClient={searchClient}>
            <SearchBox/>
            <RefinementList attribute='plugin'/>
            <InfiniteHits hitComponent={Hit}/>
            <Pagination/>
        </InstantSearch>
        </div>
    );
}

const Hit = ({ hit }) => (
  <article key={hit.id}>
    <h1>{hit.source}</h1>
    <p>{hit.plugin}</p>
  </article>
);

