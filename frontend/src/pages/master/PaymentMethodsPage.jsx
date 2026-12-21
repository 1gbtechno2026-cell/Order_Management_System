import { MasterDataPage } from "../../components/MasterDataPage";
import { paymentMethods } from "../../services/resources";
import { CAN_WRITE_MASTER } from "../../utils/roles";

export function PaymentMethodsPage() {
  return (
    <MasterDataPage
      resourceKey="payment-methods"
      resource={paymentMethods}
      title="Payment Methods"
      description="COD, Card, RTGS, and any others you add."
      idField="payment_method_id"
      searchPlaceholder="Search method name..."
      writeRoles={CAN_WRITE_MASTER}
      columns={[{ key: "method_name", header: "Method Name" }]}
      fields={[{ name: "method_name", label: "Method Name", required: true }]}
    />
  );
}
