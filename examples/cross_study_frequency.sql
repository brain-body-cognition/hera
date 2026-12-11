-- Deterministic teaching subset from two independently sampled source studies.
-- Both have English whole-text word opportunities with lexical frequencies.
-- Independently sampled 24-reader groups and 650-observation samples
-- prevent the larger MECO L2 corpus from dominating by dataset size alone.
WITH eligible AS (
  SELECT a.source_namespace AS corpus,
         CAST(k.source_record AS VARCHAR) AS reader,
         CAST(e.word_key AS VARCHAR) AS item,
         CAST(e.gd AS DOUBLE) AS gd,
         CAST(t.word_len AS DOUBLE) AS word_length,
         CAST(w.zipf_wordfreq AS DOUBLE) AS zipf,
         e.reading_event_id AS event_id
  FROM reading_events e
  JOIN dataset_aliases a USING(dataset_id)
  JOIN participant_record_keys k USING(participant_record_id)
  JOIN text_tokens t ON t.dataset_id=e.dataset_id AND t.doc_id=e.doc_id
    AND t.text_id=e.text_id AND t.word_pos=e.word_pos AND t.word_key=e.word_key
  JOIN word_lexicon_en w ON w.word_key=e.word_key
  WHERE a.archive_name='HERA' AND a.source_namespace IN ('provo','meco_l2')
    AND e.text_lang = 'en'
    AND e.observation_grain = 'word'
    AND e.gd BETWEEN 80 AND 1500
    AND t.word_len BETWEEN 2 AND 12
    AND w.zipf_wordfreq BETWEEN 1 AND 7
    AND e.word_key IS NOT NULL
    AND e.author_excluded IS DISTINCT FROM TRUE
    AND e.practice IS DISTINCT FROM TRUE
),
item_pool AS (
  SELECT corpus,item,COUNT(*) AS n
  FROM eligible
  GROUP BY corpus,item
  HAVING COUNT(*) >= 20
),
selected_items AS (
  SELECT corpus,item
  FROM item_pool
  QUALIFY ROW_NUMBER() OVER (PARTITION BY corpus ORDER BY hash(item)) <= 35
),
reader_pool AS (
  SELECT corpus,reader
  FROM eligible JOIN selected_items USING(corpus,item)
  GROUP BY corpus,reader
  HAVING COUNT(*) >= 20
),
selected_readers AS (
  SELECT corpus,reader
  FROM reader_pool
  QUALIFY ROW_NUMBER() OVER (PARTITION BY corpus ORDER BY hash(reader)) <= 24
),
samples AS (
  SELECT eligible.corpus,reader,item,gd,word_length,zipf,event_id
  FROM eligible JOIN selected_items USING(corpus,item)
                JOIN selected_readers USING(corpus,reader)
)
SELECT corpus,reader,item,gd,word_length,zipf
FROM samples
QUALIFY ROW_NUMBER() OVER (PARTITION BY corpus ORDER BY hash(event_id)) <= 650
ORDER BY corpus,reader,item;
