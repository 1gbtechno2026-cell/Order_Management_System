import { MasterDataPage } from "../../components/MasterDataPage";
import { banks } from "../../services/resources";
import { CAN_WRITE_MASTER } from "../../utils/roles";

export function BanksPage() {
  return (
    <MasterDataPage
      resourceKey="banks"
      resource={banks}
      title="Banks"
      description="Banks your companies hold accounts at — e.g. ICICI, HDFC. Used on Payment Cards, orders, and inward fund entries so spend always reconciles to the right account."
      idField="bank_id"
      searchPlaceholder="Search bank name..."
      writeRoles={CAN_WRITE_MASTER}
      columns={[{ key: "bank_name", header: "Bank Name" }]}
      fields={[{ name: "bank_name", label: "Bank Name", required: true, placeholder: "e.g. ICICI" }]}
    />
  );
}
