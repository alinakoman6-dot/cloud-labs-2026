-- Таблиці, потрібні хмарним лабораторним (ідемпотентний скрипт, виконується при кожному старті)

-- Lab 2, бонус 6: результати асинхронних операцій з черги.
-- PRIMARY KEY по op_id гарантує, що повторна доставка того самого
-- повідомлення з SQS (at-least-once) не створить другого запису.
CREATE TABLE IF NOT EXISTS async_operations (
  op_id CHAR(36) NOT NULL,
  child_id INT NULL,
  processed_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (op_id)
) ENGINE = InnoDB;
