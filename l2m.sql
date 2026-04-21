SELECT * FROM l2m
LIMIT 1;

SELECT DISTINCT(call)
FROM l2m;

SELECT DISTINCT(type)
FROM l2m;

SELECT committing
    , SUM(CASE WHEN committing THEN 1 ELSE 0 END) AS ms
FROM l2m
WHERE 
    committing != away_team OR
    committing != home_team
    committing LIKE 'Cav%'
GROUP BY committing

SELECT *
FROM l2m
WHERE decision = 'INC' AND
    call = 'FOUL' AND
    (type LIKE 'PERSONAL' OR type LIKE '%PERSONAL')
ORDER BY date DESC;

SELECT call, type
FROM l2m
GROUP BY call, type;

WITH calls AS (
    SELECT
    call,
    type,
    SUM(decision = 'CC') AS CC,
    SUM(decision = 'IC') AS IC,
    SUM(decision = 'INC') AS INC
    FROM l2m
    GROUP BY type
)
SELECT *,
    ROUND(100.0 * CC / (CC + IC), 2) AS Accuracy,
    ROUND(100.0 * CC / (CC + INC), 2) AS Recognition
FROM calls
WHERE CC + IC + INC >= 20
ORDER BY Recognition DESC,
    Accuracy DESC;

    period

SELECT min(game_date) 
FROM l2m;

SELECT COUNT(*) FROM l2m;
SELECT COUNT(*) FROM l2m_updated;

SELECT
    MIN("date")
    , MIN(GameDate)
    , MAX("date")
    , MAX(GameDate)
FROM l2m_updated;   