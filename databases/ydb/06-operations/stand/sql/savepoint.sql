BEGIN;
INSERT INTO sp VALUES (1, 'before savepoint');
SAVEPOINT a;
INSERT INTO sp VALUES (2, 'after savepoint');
ROLLBACK TO SAVEPOINT a;
COMMIT;
SELECT id, name FROM sp ORDER BY id;
