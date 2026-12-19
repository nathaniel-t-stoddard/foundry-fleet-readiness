/**
 * Foundry-only: function-backed Action "transferPart" as it is deployed in a Foundry Code
 * Repository. It imports the Ontology SDK that Foundry generates for the repository
 * (`@ontology/sdk`), so it is excluded from the local type-check (see tsconfig.json).
 * The local emulator implements the same edits in backend/app/ontology/actions.py, covered
 * by backend/tests/integration/test_actions.py.
 */
import type { Client, Osdk } from "@osdk/client";
import type { Edits, Integer } from "@osdk/functions";
import { createEditBatch, UserFacingError } from "@osdk/functions";
import { InventoryPosition, PartTransfer, TransferLane, WorkOrder, type Depot, type Part } from "@ontology/sdk";

type OntologyEdit = Edits.Object<InventoryPosition> | Edits.Object<PartTransfer> | Edits.Object<WorkOrder>;

export default async function transferPart(
  client: Client,
  part: Osdk.Instance<Part>,
  fromDepot: Osdk.Instance<Depot>,
  toDepot: Osdk.Instance<Depot>,
  quantity: Integer,
  workOrder?: Osdk.Instance<WorkOrder>,
): Promise<OntologyEdit[]> {
  if (fromDepot.depotId === toDepot.depotId) throw new UserFacingError("Origin and destination must differ.");
  const origin = await client(InventoryPosition).fetchOne(`${fromDepot.depotId}|${part.partNumber}`);
  if ((origin.qtyAvailable ?? 0) < quantity) throw new UserFacingError("Not enough available stock at the origin depot.");
  const lane = await client(TransferLane).fetchOne(`${fromDepot.depotId}->${toDepot.depotId}`);

  const batch = createEditBatch<OntologyEdit>(client);
  const now = new Date();
  batch.update(origin, {
    qtyOnHand: (origin.qtyOnHand ?? 0) - quantity,
    qtyAvailable: (origin.qtyAvailable ?? 0) - quantity,
    belowReorderPoint: (origin.qtyAvailable ?? 0) - quantity < (origin.reorderPoint ?? 0),
  });
  batch.create(PartTransfer, {
    transferId: `PT-${now.getTime().toString(36).toUpperCase()}`,
    partNumber: part.partNumber,
    originDepotId: fromDepot.depotId,
    destinationDepotId: toDepot.depotId,
    quantity,
    workOrderId: workOrder?.workOrderId,
    status: "in_transit",
    requestedAt: now.toISOString(),
    eta: new Date(now.getTime() + (lane.transitHours ?? 0) * 3_600_000).toISOString(),
  });
  if (workOrder) batch.update(workOrder, { status: "parts_in_transit" });
  return batch.getEdits();
}
