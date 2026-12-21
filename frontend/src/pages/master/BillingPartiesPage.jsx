import { MasterDataPage } from "../../components/MasterDataPage";
import { billingParties } from "../../services/resources";
import { CAN_WRITE_MASTER } from "../../utils/roles";

export function BillingPartiesPage() {
  return (
    <MasterDataPage
      resourceKey="billing-parties"
      resource={billingParties}
      title="Billing Parties"
      description="GST-registered buyers. Each gets a short Code you can write in your ordering file instead of GST No./Name/Pincode - an order using the Code inherits this party's Pincode automatically. New parties are also created automatically during Excel import when a GST No./Name is given directly."
      idField="billing_party_id"
      searchPlaceholder="Search GST name, GST no., or code..."
      writeRoles={CAN_WRITE_MASTER}
      columns={[
        { key: "gst_name", header: "GST Name" },
        { key: "gst_no", header: "GST No." },
        { key: "billing_code", header: "Code" },
        { key: "state", header: "State" },
        { key: "city", header: "City" },
        { key: "pincode", header: "Pincode" },
      ]}
      fields={[
        { name: "gst_name", label: "GST Name", required: true },
        { name: "gst_no", label: "GST No." },
        { name: "state", label: "State", hint: "Feeds the auto-generated Code below, e.g. \"Haryana\" -> \"HR\"." },
        { name: "city", label: "City", hint: "Feeds the auto-generated Code below, e.g. \"Gurugram\" -> \"GUR\"." },
        { name: "pincode", label: "Pincode", hint: "Used to auto-fill delivery pincode on orders that reference this party by Code." },
        { name: "billing_code", label: "Code", hint: "Leave blank to auto-generate one from State/City/GST Name, e.g. \"B-HR-GUR-PT\"." },
      ]}
    />
  );
}
