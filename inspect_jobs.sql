-- Show the table definition
SELECT sql
FROM sqlite_master
WHERE type = 'table' AND name = 'jobs';

-- Show the columns
PRAGMA table_info(jobs);

-- Show all saved jobs
SELECT * FROM jobs;

-- Count saved jobs
SELECT COUNT(*) AS total_jobs FROM jobs;