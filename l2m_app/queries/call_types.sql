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