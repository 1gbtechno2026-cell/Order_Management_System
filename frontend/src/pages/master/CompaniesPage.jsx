import { MasterDataPage } from "../../components/MasterDataPage";
import { companies } from "../../services/resources";
import { CAN_WRITE_MASTER } from "../../utils/roles";

export function CompaniesPage() {
  return (
    <MasterDataPage
      resourceKey="companies"
      resource={companies}
      title="Companies"
      description="Your own business entities that hold bank accounts and fund orders — e.g. DASHMOBILE. Not your customers or platforms."
      idField="company_id"
      searchPlaceholder="Search company name or GST no..."
      writeRoles={CAN_WRITE_MASTER}
      columns={[
        { key: "company_name", header: "Company Name" },
        { key: "gst_no", header: "GST No.", render: (r) => r.gst_no || "-" },
      ]}
      fields={[
        { name: "company_name", label: "Company Name", required: true, placeholder: "e.g. DASHMOBILE" },
        {
          name: "gst_no",
          label: "GST No.",
          placeholder: "e.g. 07AAAAA0000A1Z5",
          hint: "This entity's own GSTIN - useful when you hold more than one GST registration, even within the same state, under different company names.",
        },
      ]}
    />
  );
}
