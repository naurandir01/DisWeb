// frontend/src/components/api/stixtypes.ts
// Shared types for the STIX 2.1 export/import feature (Partie 3).

export interface CaseEntry {
    id_case: string;
    case_name: string;
    case_description?: string | null;
}

export interface SourceEntry {
    id_source: string;
    source_name: string;
    source_type?: string | null;
    source_version?: string | null;
    source_os?: string | null;
}

export interface ReportEntry {
    created?: number;
    duplicates?: number;
    skipped?: number;
    // importer may include per-object detail lists; kept loose on purpose
    [key: string]: unknown;
}

export interface ValidateReport {
    objects: number;
    importable: number;
    other: number;
}

export interface StixBundle {
    type: 'bundle';
    id: string;
    objects: any[];
}
