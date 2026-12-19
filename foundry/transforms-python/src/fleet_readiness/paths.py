"""Dataset paths. In Foundry these resolve inside the project; locally they map into data/foundry/."""

ROOT = "/FleetReadiness"

# raw: landed by Data Connection syncs (all-string columns, exactly as extracted)
RAW_DEPOTS = f"{ROOT}/raw/depots"
RAW_ASSETS = f"{ROOT}/raw/cmms_assets"
RAW_WORK_ORDERS = f"{ROOT}/raw/cmms_work_orders"  # append-only: one transaction per sync batch
RAW_TECHNICIANS = f"{ROOT}/raw/cmms_technicians"
RAW_PARTS = f"{ROOT}/raw/erp_parts_catalog"
RAW_INVENTORY = f"{ROOT}/raw/erp_inventory"
RAW_TELEMETRY = f"{ROOT}/raw/telemetry_daily"
RAW_MISSIONS = f"{ROOT}/raw/ops_missions"

# clean: typed, deduplicated, conformed codes
CLEAN_DEPOTS = f"{ROOT}/clean/depots"
CLEAN_ASSETS = f"{ROOT}/clean/assets"
CLEAN_WORK_ORDER_LOG = f"{ROOT}/clean/work_order_log"  # incremental, append-only event log
CLEAN_WORK_ORDERS = f"{ROOT}/clean/work_orders_current"  # latest state per work order
CLEAN_TECHNICIANS = f"{ROOT}/clean/technicians"
CLEAN_PARTS = f"{ROOT}/clean/parts"
CLEAN_INVENTORY = f"{ROOT}/clean/inventory"
CLEAN_TELEMETRY = f"{ROOT}/clean/telemetry_daily"
CLEAN_MISSIONS = f"{ROOT}/clean/missions"

# enriched / analytics
ASSET_HEALTH = f"{ROOT}/enriched/asset_health_features"
ASSET_READINESS = f"{ROOT}/enriched/asset_readiness"

# ontology backing datasets (one per object type)
ONT_DEPOT = f"{ROOT}/ontology/depot"
ONT_ASSET = f"{ROOT}/ontology/asset"
ONT_WORK_ORDER = f"{ROOT}/ontology/work_order"
ONT_PART = f"{ROOT}/ontology/part"
ONT_INVENTORY_POSITION = f"{ROOT}/ontology/inventory_position"
ONT_MISSION = f"{ROOT}/ontology/mission"
ONT_TECHNICIAN = f"{ROOT}/ontology/technician"
ONT_TRANSFER_LANE = f"{ROOT}/ontology/transfer_lane"
ONT_PART_TRANSFER = f"{ROOT}/ontology/part_transfer"
