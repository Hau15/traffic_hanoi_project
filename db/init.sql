-- Tạo schema traffic_db khi container MySQL khởi động lần đầu (volume trống).
-- Sinh từ database đang chạy (SHOW CREATE TABLE); các script cũng tự bổ sung
-- road_geometry, etl_state, fact_cell_flow, cột lat/lon nếu thiếu (xem pipeline/db.py).
SET NAMES utf8mb4;
USE traffic_db;

CREATE TABLE IF NOT EXISTS `dim_time` (
  `time_id` int NOT NULL AUTO_INCREMENT,
  `record_time` datetime DEFAULT NULL,
  `record_date` date DEFAULT NULL,
  `record_hour` int DEFAULT NULL,
  `day_of_week` int DEFAULT NULL,
  PRIMARY KEY (`time_id`),
  UNIQUE KEY `record_time` (`record_time`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS `dim_location` (
  `location_id` int NOT NULL AUTO_INCREMENT,
  `from_road` varchar(255) DEFAULT NULL,
  `to_road` varchar(255) DEFAULT NULL,
  PRIMARY KEY (`location_id`),
  UNIQUE KEY `loc_unique` (`from_road`,`to_road`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS `fact_traffic` (
  `fact_id` int NOT NULL AUTO_INCREMENT,
  `incident_id` varchar(100) DEFAULT NULL,
  `time_id` int DEFAULT NULL,
  `location_id` int DEFAULT NULL,
  `magnitude_of_delay` int DEFAULT NULL,
  `length` int DEFAULT NULL,
  `delay` int DEFAULT NULL,
  `lat` double DEFAULT NULL,
  `lon` double DEFAULT NULL,
  PRIMARY KEY (`fact_id`),
  KEY `time_id` (`time_id`),
  KEY `location_id` (`location_id`),
  CONSTRAINT `fact_traffic_ibfk_1` FOREIGN KEY (`time_id`) REFERENCES `dim_time` (`time_id`),
  CONSTRAINT `fact_traffic_ibfk_2` FOREIGN KEY (`location_id`) REFERENCES `dim_location` (`location_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS `fact_flow` (
  `flow_id` int NOT NULL AUTO_INCREMENT,
  `road_name` varchar(255) DEFAULT NULL,
  `record_time` datetime DEFAULT NULL,
  `current_speed` int DEFAULT NULL,
  `free_flow_speed` int DEFAULT NULL,
  `travel_time` int DEFAULT NULL,
  `confidence` float DEFAULT NULL,
  `api_source` varchar(50) DEFAULT 'tomtom',
  PRIMARY KEY (`flow_id`),
  KEY `idx_flow_time` (`record_time`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS `traffic_incidents` (
  `id` int NOT NULL AUTO_INCREMENT,
  `incident_id` varchar(100) DEFAULT NULL,
  `magnitude_of_delay` int DEFAULT NULL,
  `from_road` varchar(255) DEFAULT NULL,
  `to_road` varchar(255) DEFAULT NULL,
  `length` int DEFAULT NULL,
  `delay` int DEFAULT NULL,
  `record_time` datetime DEFAULT NULL,
  `lat` double DEFAULT NULL,
  `lon` double DEFAULT NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS `road_geometry` (
  `road_name` varchar(255) NOT NULL,
  `api_source` varchar(50) DEFAULT NULL,
  `paths` json NOT NULL,
  `updated_at` datetime NOT NULL,
  PRIMARY KEY (`road_name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS `fact_cell_flow` (
  `record_time` datetime NOT NULL,
  `source` varchar(16) NOT NULL,
  `h3_cell` bigint unsigned NOT NULL,
  `road_m` smallint unsigned NOT NULL,
  `closed_m` smallint unsigned NOT NULL,
  `jam_m` smallint unsigned NOT NULL,
  `speed_ratio` float DEFAULT NULL,
  PRIMARY KEY (`record_time`,`source`,`h3_cell`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS `etl_state` (
  `name` varchar(100) NOT NULL,
  `last_id` bigint NOT NULL,
  `updated_at` datetime NOT NULL,
  PRIMARY KEY (`name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS `weather_hourly` (
  `hour_start` datetime NOT NULL,
  `temperature_c` float DEFAULT NULL,
  `precipitation_mm` float DEFAULT NULL,
  `weather_code` smallint DEFAULT NULL,
  `cloud_cover_pct` tinyint unsigned DEFAULT NULL,
  `humidity_pct` tinyint unsigned DEFAULT NULL,
  `wind_kmh` float DEFAULT NULL,
  `updated_at` datetime NOT NULL,
  PRIMARY KEY (`hour_start`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS `weather_area_hourly` (
  `hour_start` datetime NOT NULL,
  `lat` decimal(8,5) NOT NULL,
  `lon` decimal(8,5) NOT NULL,
  `precipitation_mm` float NOT NULL,
  `updated_at` datetime NOT NULL,
  PRIMARY KEY (`hour_start`,`lat`,`lon`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
