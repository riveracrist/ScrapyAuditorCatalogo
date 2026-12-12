# Report previews

Open the [English report](report-preview.html) or [Spanish report](report-preview.es.html) directly in a browser. Both self-contained files were regenerated from the current audit/report code on 2026-12-12. The PNG images are screenshots of these reports. [preview-evidence.json](preview-evidence.json) records lineage IDs, output hashes, screenshot hashes and observed counts.

Input: four **hand-authored synthetic raw records** from the unit-test fixture. Scrapy and the HTML parser were not executed for this preview. It demonstrates raw → normalization → audit → exports → SQLite → HTML, not a verified HTML extraction or a real crawl.

Observed classification: one valid, one warning, one invalid and one duplicate. Two records were accepted, two rejected, and acceptance was 50%. The first SQLite import inserted the audit; the identical second import was a no-op. The fixture covers original-value issues, missing UPC, invalid optional rating and a poorer duplicate.

The implementation workspace also contains the underlying generated `data/` and `reports/` artifacts; those directories are intentionally ignored by Git. The HTML snapshots, screenshots and evidence JSON are distributable examples. To reproduce the separate full HTML demonstration after installing Scrapy, use the guarded `scripts/offline_demo.py` command in the main README.
