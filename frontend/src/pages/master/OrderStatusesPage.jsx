import { MasterDataPage } from "../../components/MasterDataPage";
import { orderStatuses } from "../../services/resources";
import { CAN_WRITE_MASTER } from "../../utils/roles";

export function OrderStatusesPage() {
  return (
    <MasterDataPage
      resourceKey="order-statuses"
      resource={orderStatuses}
      title="Order Statuses"
      description="The order lifecycle: Placed, Delivered, Cancelled, and any others you need."
      idField="status_id"
      searchPlaceholder="Search status name..."
      writeRoles={CAN_WRITE_MASTER}
      columns={[
        { key: "status_name", header: "Status Name" },
        { key: "sort_order", header: "Sort Order" },
      ]}
      fields={[
        { name: "status_name", label: "Status Name", required: true },
        { name: "sort_order", label: "Sort Order", type: "number" },
      ]}
    />
  );
}
