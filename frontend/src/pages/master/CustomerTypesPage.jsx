import { MasterDataPage } from "../../components/MasterDataPage";
import { customerTypes } from "../../services/resources";
import { CAN_WRITE_MASTER } from "../../utils/roles";

export function CustomerTypesPage() {
  return (
    <MasterDataPage
      resourceKey="customer-types"
      resource={customerTypes}
      title="Customer Types"
      description="B2B and B2C — how each order was placed."
      idField="customer_type_id"
      searchPlaceholder="Search customer type..."
      writeRoles={CAN_WRITE_MASTER}
      columns={[{ key: "customer_type", header: "Customer Type" }]}
      fields={[{ name: "customer_type", label: "Customer Type", required: true, placeholder: "e.g. B2B" }]}
    />
  );
}
