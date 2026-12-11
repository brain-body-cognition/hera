"""Study design schema shared by source adapters and the catalogue compiler."""
import json

TABLE = ('One row per corpus namespace describing the original study design. '
         'See details for scoped evidence, related papers and release measurement coverage.')
COLUMNS = {
    'corpus': 'HERA source namespace, unique here and in corpora.',
    'paper_title': 'Title of the principal source publication or dataset document.',
    'paper_doi': 'DOI of the principal study document, where verified.',
    'paper_url': 'Public landing page of the principal study document.',
    'source_kind': 'Type of source document, such as article, poster or data documentation.',
    'population': 'Source-coded participant population categories.',
    'reader_language': 'Reader language groups in the original study.',
    'reading_task': 'Source-coded reading task categories.',
    'text_unit': 'Unit of material presented to readers.',
    'naturalness': 'Source-coded naturalness of the reading materials.',
    'comprehension_check': 'When or whether comprehension was tested.',
    'script': 'Writing systems in the study.',
    'reading_direction': 'Direction of reading as coded in the atlas.',
    'tracker': 'Source-reported eye tracker models, retaining reported scope.',
    'sampling_frequency': 'Source-reported sampling frequency and scope. See details.numeric_ranges for numeric bounds and units.',
    'viewing_distance': 'Source-reported viewing distance and scope. Site-specific geometry is in details.display_geometry.',
    'line_layout': 'Line layout categories, where established.',
    'event_detection': 'Source-coded fixation or event detector categories.',
    'short_fixation': 'Source-coded treatment of short fixations.',
    'line_correction': 'Source-coded vertical fixation correction.',
    'details': 'JSON object containing scoped design and processing records, site geometry, reading axes, measurement coverage and publication provenance.',
}


def adapter_record(corpus, metadata, design):
    """Make one design row from source-adapter declarations."""
    unexpected = design.keys() - COLUMNS.keys()
    if 'corpus' in design:
        raise ValueError('Declare the corpus ID in the adapter, outside STUDY_DESIGN')
    if unexpected:
        raise ValueError(f'Unexpected study design fields for {corpus}: {unexpected}')
    record = dict.fromkeys(COLUMNS)
    record.update(corpus=corpus, tracker=metadata.get('tracker_model'),
                  sampling_frequency=metadata.get('sampling_hz'),
                  viewing_distance=metadata.get('viewing_distance_cm'))
    record.update(design)
    details = record['details'] or {}
    if not isinstance(details, dict):
        raise ValueError('Study design details must be a JSON object')
    return {k: json.dumps(details, ensure_ascii=False, allow_nan=False) if k == 'details'
            else str(v) if v is not None else None for k, v in record.items()}
