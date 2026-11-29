-- Runs once, the first time the database volume is created.
-- Tests use this separate database and empty it freely, so they never touch dev data.
CREATE DATABASE apptracker_test;
