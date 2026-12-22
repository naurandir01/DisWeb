// frontend/src/components/source/pluginTaxonomy.ts
/**
 * Taxonomy for grouping Dissect plugins in the "Plugins" launch dialog.
 *
 * Approach (agreed design): name-pattern based categorisation (Option A),
 * refined by doc-keyword hints (refinement of B) so that plugins whose name
 * says little (e.g. "srum", "srum.resolvecli") still land correctly.
 * Everything that matches nothing falls back to "other" — visible, never lost.
 *
 * TAXONOMIES ARE OS-SPECIFIC: the source's source_os picks the set.
 */

export interface CategoryDef {
    id: string;
    label: string;
    match: RegExp[];        // matched against the plugin NAME (full word path)
    docHints: RegExp[];     // matched against the plugin DOC (weaker signal)
}

export interface Taxonomy {
    [categoryId: string]: CategoryDef;
}

// ---------------------------------------------------------------------------
// Windows taxonomy
// ---------------------------------------------------------------------------
export const WINDOWS_TAXONOMY: Taxonomy = {
    network: {
        id: 'network',
        label: 'Network',
        match: [/\bnetwork/, /\bips\b/, /\bnetstat/, /\bsockets?\b/, /\bnethist/, /\bfirewall/],
        docHints: [/network connection/i, /\bsocket/i, /\binterface\b/i, /ip address/i],
    },
    execution: {
        id: 'execution',
        label: 'Execution & autoruns',
        match: [/\bprefetch\b/, /\bamcache\b/, /\bshimcache\b/, /\buserassist\b/,
                /\brunkeys\b/, /\bbam\b/, /\bjumplists?\b/, /\bmuicache\b/,
                /\bsyscache\b/, /\bservices\b/, /\btasks\b/, /\bschedlgu\b/, /\bappcompatflags\b/],
        docHints: [/program execution/i, /shim ?cache/i, /prefetch/i, /autorun/i, /scheduled task/i],
    },
    registry: {
        id: 'registry',
        label: 'Registry',
        match: [/\bregf\b/, /\bregistry\b/, /\bntuser\b/, /\bsam\b/, /\bsys(sys)?\b/, /\bsoftware\b/],
        docHints: [/registry (key|hive|value)/i],
    },
    files: {
        id: 'files',
        label: 'File system & artifacts',
        match: [/\bmft\b/, /\busnjrnl\b|\busn\b/, /\bwalkfs\b/, /\brecyclebin\b|\brdpside/i,
                /\blnk\b/, /\bjumplist\b/, /\bthumbcache\b/, /\bshellbags?\b/, /\btrusteddocs\b/,
                /\brecentlyused\b/, /\brecentfilecache\b/, /\bmounted?\b/, /\bsearches\b/],
        docHints: [/file system/i, /deleted file/i, /recycle bin/i, /shell item/i],
    },
    user_activity: {
        id: 'user_activity',
        label: 'User activity',
        match: [/\bactivity(?:|cache)\b/, /\bnotifications\b/, /\bmru\b/, /\brdp[\w.]*\b/,
                /\bwmipersist\b/, /\bshellcore\b/, /\bconsole\b/, /\bterminalprofile\b/],
        docHints: [/user activity/i, /recently used/i, /jump list/i],
    },
    browser: {
        id: 'browser',
        label: 'Browser',
        match: [/\bbrowser\b/, /\bchromium\b/, /\bwebcache\b/, /\bhistory\b/, /\bdownloads\b/],
        docHints: [/browser (history|download)/i],
    },
    credentials: {
        id: 'credentials',
        label: 'Credentials & secrets',
        match: [/\bdpapi\b/, /\blsa\b/, /\bcredhist\b/, /\bkeyprovider\b/, /\bcertificate\b/, /\bpassword\b/],
        docHints: [/credential/i, /master key/i, /secret/i],
    },
    malware: {
        id: 'malware',
        label: 'Defense & detection',
        match: [/\bdefender\b/, /\bquarantine\b/, /\bwercollreportarchive\b/, /\bwer\b/, /\bauditpol\b/],
        docHints: [/antivirus/i, /detection/i, /quarantine/i],
    },
    system: {
        id: 'system',
        label: 'System info',
        match: [/\bversion\b/, /\bos\b/, /\bhostname\b/, /\btimezone\b/, /\blanguage\b/,
                /\barchitectur\w*\b/, /\benv(ironment)?\b/, /\buuid\b/, /\bcomputername\b/,
                /\binterfaces\b/, /\busers\b/, /\bgroups\b/, /\bshutdown\b/, /\buptime\b/, /\bphysmem\b/],
        docHints: [/operating system/i, /system information/i, /machine name/i],
    },
    packages: {
        id: 'packages',
        label: 'Software & updates',
        match: [/\bapplications\b/, /\bappx\b/, /\bdrivers\b/, /\bwua\b/, /\bsqmdata\b/, /\bproductkey\b/, /\bhotfixes?\b/],
        docHints: [/installed (application|software)/i, /update history/i],
    },
};

// ---------------------------------------------------------------------------
// Linux taxonomy
// ---------------------------------------------------------------------------
export const LINUX_TAXONOMY: Taxonomy = {
    network: {
        id: 'network',
        label: 'Network',
        match: [/\bnetstat\b/, /\biptables\b/, /\bnethist\b/, /\bsockestats\b/, /\bsockets?\b/, /\bnm[\w.]*\b/],
        docHints: [/network connection/i, /\bsocket/i, /iptables/i],
    },
    execution: {
        id: 'execution',
        label: 'Execution & logs',
        match: [/\bjournal\b/, /\blastlog\b/, /\butmp\b/, /\bbtmp\b/, /\bwtmp\b/, /\bcrontabs?\b|\bcronjobs\b/,
                /\bhist(or)?y\b/, /\bacess ?logs?\b/, /\bauth ?logs?\b/, /\bsudo\b/, /\bsshd?\b/],
        docHints: [/journal/i, /login record/i, /command history/i, /cron/i],
    },
    files: {
        id: 'files',
        label: 'File system',
        match: [/\bwalkfs\b/, /\bdeleted?\b/, /\btrash\b/, /\blocate\b/, /\bdocker\b/, /\bcontainers?\b/],
        docHints: [/file system/i, /deleted file/i],
    },
    system: {
        id: 'system',
        label: 'System info',
        match: [/\bversion\b/, /\bos\b/, /\bhostname\b/, /\buptime\b/, /\benviron\b/, /\bcmdline\b/,
                /\busers\b/, /\bgroups\b/, /\bshadow\b/, /\bpasswd\b/, /\bphysmem\b/, /\bdatetime\b/],
        docHints: [/operating system/i, /distribution/i],
    },
    packages: {
        id: 'packages',
        label: 'Packages',
        match: [/\bdpkg\b/, /\brpm\b/, /\byum\b/, /\bapt\b/, /\bsnap\b/, /\bzypper\b/, /\bgeneric packages\b/],
        docHints: [/package manager/i, /installed package/i],
    },
    crypto: {
        id: 'crypto',
        label: 'SSH & crypto',
        match: [/\bssh\b/, /\bknown[_ ]?hosts?\b/, /\bgpg\b/, /\bssl\b/, /\bcertificat\w*\b/],
        docHints: [/ssh (key|host)/i, /certificate/i],
    },
};

// ---------------------------------------------------------------------------
// macOS taxonomy
// ---------------------------------------------------------------------------
export const MACOS_TAXONOMY: Taxonomy = {
    network: {
        id: 'network',
        label: 'Network',
        match: [/\bnethist\b/, /\bnetstat\b/, /\bsockets?\b/, /\bwifi\b/, /\baquiline\b/],
        docHints: [/network connection/i, /wi-?fi/i],
    },
    execution: {
        id: 'execution',
        label: 'Execution & logs',
        match: [/\bunifiedlog\b|\blog\b/, /\bquarantine\b/, /\blaunch(?:agents|daemons)\b/,
                /\bfsevents\b/, /\boutset\b/, /\bcrashreport\w*\b/],
        docHints: [/unified log/i, /quarantine event/i, /launch agent/i],
    },
    files: {
        id: 'files',
        label: 'File system',
        match: [/\bwalkfs\b/, /\btrash\b/, /\bplist\b/, /\bfseventsd?\b/],
        docHints: [/file system/i, /plist/i],
    },
    user_activity: {
        id: 'user_activity',
        label: 'User activity',
        match: [/\brecentlyused\b/, /\bknowledge[cC]\b/, /\bwevent\b/],
        docHints: [/recently used/i, /knowledge/i],
    },
    system: {
        id: 'system',
        label: 'System info',
        match: [/\bversion\b/, /\bhostname\b/, /\benviron\b/, /\busers\b/, /\bhardware\b/, /\bdatetime\b/],
        docHints: [/macos version/i, /hardware/i],
    },
    applications: {
        id: 'applications',
        label: 'Applications',
        match: [/\bapplications\b/, /\binstallationevents?\b/, /\bmau\b/, /\btcc\b/],
        docHints: [/installed application/i],
    },
};

/** Bucket for anything that matches no category — always rendered last. */
export const OTHER_CATEGORY: CategoryDef = {
    id: 'other',
    label: 'Other',
    match: [],
    docHints: [],
};

export function taxonomyFor(os: string | undefined | null): Taxonomy {
    switch ((os ?? '').toLowerCase()) {
        case 'windows': return WINDOWS_TAXONOMY;
        case 'linux': return LINUX_TAXONOMY;
        case 'macos': return MACOS_TAXONOMY;
        default: return WINDOWS_TAXONOMY;
    }
}

/**
 * Classify one plugin. Order matters: name patterns win over doc hints,
 * and categories are evaluated top-down so specific buckets (browser,
 * credentials) catch their plugins before generic ones (system).
 */
export function classifyPlugin(
    plugin: { name: string; doc?: string | null },
    taxonomy: Taxonomy,
): string {
    const name = plugin.name ?? '';
    const doc = plugin.doc ?? '';
    for (const cat of Object.values(taxonomy)) {
        if (cat.match.some(rx => rx.test(name))) return cat.id;
    }
    for (const cat of Object.values(taxonomy)) {
        if (doc && cat.docHints.some(rx => rx.test(doc))) return cat.id;
    }
    return OTHER_CATEGORY.id;
}
