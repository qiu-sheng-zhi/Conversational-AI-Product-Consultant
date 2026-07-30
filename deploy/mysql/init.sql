USE product_ai;
SET NAMES utf8mb4;

CREATE TABLE IF NOT EXISTS products (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    sku VARCHAR(64) NOT NULL UNIQUE,
    name VARCHAR(255) NOT NULL,
    brand VARCHAR(128) NOT NULL DEFAULT '',
    model VARCHAR(128) NOT NULL DEFAULT '',
    category VARCHAR(128) NOT NULL,
    description TEXT NOT NULL,
    price DECIMAL(12,2) NULL,
    specifications JSON NOT NULL,
    scenarios JSON NOT NULL,
    tags JSON NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_product_category_enabled(category, enabled),
    INDEX idx_product_brand_model(brand, model),
    INDEX idx_product_name(name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS conversations (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    session_id VARCHAR(64) NOT NULL UNIQUE,
    user_id VARCHAR(64) NOT NULL,
    title VARCHAR(255) NOT NULL DEFAULT '新会话',
    summary TEXT NULL,
    profile JSON NOT NULL,
    last_message_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_conversation_user_updated(user_id, updated_at),
    INDEX idx_conversation_last_message(last_message_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS messages (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    conversation_id BIGINT NOT NULL,
    user_id VARCHAR(64) NOT NULL,
    role VARCHAR(16) NOT NULL,
    content TEXT NOT NULL,
    intent VARCHAR(64) NULL,
    trace_id VARCHAR(64) NULL,
    citations JSON NOT NULL,
    token_usage JSON NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_message_conversation FOREIGN KEY (conversation_id)
      REFERENCES conversations(id) ON DELETE CASCADE,
    INDEX idx_message_conversation_id_id(conversation_id, id),
    INDEX idx_message_user_created(user_id, created_at),
    INDEX idx_message_trace(trace_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO products
  (sku, name, brand, model, category, description, price, specifications, scenarios, tags)
VALUES
  ('HT-A100', 'A100 工业手持终端', 'XiamTech', 'A100', '工业手持终端',
   '轻量级条码采集终端，适用于零售和普通仓储盘点。', 3299.00,
   JSON_OBJECT('处理器','八核 2.0GHz','内存','4GB+64GB','防护等级','IP65','续航','10小时','扫码引擎','一维/二维'),
   JSON_ARRAY('零售盘点','普通仓储','物流分拣'), JSON_ARRAY('轻量','扫码','Android')),
  ('HT-A200', 'A200 加固型手持终端', 'XiamTech', 'A200', '工业手持终端',
   '面向冷链和户外物流的加固终端，支持低温环境和手套操作。', 4999.00,
   JSON_OBJECT('处理器','八核 2.4GHz','内存','6GB+128GB','防护等级','IP67','续航','16小时','工作温度','-20℃~55℃','扫码引擎','远距二维'),
   JSON_ARRAY('冷链仓储','户外物流','制造巡检'), JSON_ARRAY('加固','低温','远距扫码','Android')),
  ('GW-G300', 'G300 工业物联网网关', 'XiamTech', 'G300', '工业网关',
   '多协议边缘采集网关，适合中小规模设备联网与数据上云。', 6800.00,
   JSON_OBJECT('上行接口','双千兆网口/4G','下行协议','Modbus RTU/TCP, OPC UA','点位数','2000','工作温度','-20℃~70℃','电源','9~36V DC'),
   JSON_ARRAY('智能制造','能源监测','设备上云'), JSON_ARRAY('边缘计算','Modbus','OPC UA')),
  ('GW-G500', 'G500 高性能边缘网关', 'XiamTech', 'G500', '工业网关',
   '支持容器化应用和本地规则计算，适合复杂产线和多协议融合。', 12800.00,
   JSON_OBJECT('上行接口','双千兆网口/5G','下行协议','Modbus, OPC UA, Profinet, MQTT','点位数','10000','内存','8GB','存储','128GB','容器','Docker'),
   JSON_ARRAY('复杂产线','预测性维护','园区能源'), JSON_ARRAY('5G','容器','边缘AI','高并发')),
  ('TS-T100', 'T100 无线温湿度传感器', 'XiamTech', 'T100', '环境传感器',
   '低功耗无线温湿度采集设备，可用于冷链与仓库环境监控。', 499.00,
   JSON_OBJECT('温度精度','±0.3℃','湿度精度','±2%RH','通信','LoRaWAN','电池寿命','3年','防护等级','IP65'),
   JSON_ARRAY('冷链仓储','药品仓库','食品运输'), JSON_ARRAY('低功耗','LoRaWAN','温湿度'))
ON DUPLICATE KEY UPDATE
  name=VALUES(name),
  brand=VALUES(brand),
  model=VALUES(model),
  category=VALUES(category),
  description=VALUES(description),
  price=VALUES(price),
  specifications=VALUES(specifications),
  scenarios=VALUES(scenarios),
  tags=VALUES(tags),
  enabled=TRUE,
  updated_at=CURRENT_TIMESTAMP;
