rule SANS-dectection
{
    meta:
        author = "Cyber Incident Responder"
        description = "Suspicious strings"
        date = "2024-01-01"

    strings:
        $s1 = "SANS" ascii wide nocase

    condition:
        any of them
}