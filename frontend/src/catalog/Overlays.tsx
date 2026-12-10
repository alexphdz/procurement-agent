import { useState } from "react";
import { Button, Drawer, KeyValue, Modal, Tabs, TextArea, Timeline, Toast, useToast } from "../design-system";
import { Group, Specimen, Specimens } from "./layout";

export function Overlays() {
  const toast = useToast();
  const [modal, setModal] = useState<null | "close" | "reject">(null);
  const [drawer, setDrawer] = useState(false);
  const [tab, setTab] = useState<"timeline" | "request">("timeline");
  return (
    <Group id="overlays" title="Overlays" note="Toasts confirm in one sentence; late outcomes stay until dismissed. Final actions get their own confirm dialog. Reference opens in a side panel.">
      <Specimens min={280}>
        <Specimen label="Toasts (static)">
          <div className="qx-col" style={{ gap: 8, alignItems: "flex-start" }}>
            <Toast>Supplier chosen: drafting the PO</Toast>
            <Toast kind="err">Couldn’t send: the supplier email bounced.</Toast>
            <Toast kind="work" onDismiss={() => undefined}>Recognized as a duplicate of PR-26-9302: no new case was created.</Toast>
          </div>
        </Specimen>
        <Specimen label="Toasts (live)">
          <div className="qx-row" style={{ gap: 8, flexWrap: "wrap" }}>
            <Button size="s" onClick={() => toast.show("RFQ approved: sending it to the suppliers")}>Confirmation</Button>
            <Button size="s" onClick={() => toast.show("The request could not be processed: the file could not be read.", { kind: "err" })}>Error</Button>
            <Button size="s" onClick={() => toast.show("New case PR-26-9311 created", { sticky: true })}>Late outcome</Button>
          </div>
        </Specimen>
        <Specimen label="Dialogs and side panel">
          <div className="qx-row" style={{ gap: 8, flexWrap: "wrap" }}>
            <Button size="s" onClick={() => setModal("close")}>Close reception now…</Button>
            <Button size="s" variant="danger" onClick={() => setModal("reject")}>Reject…</Button>
            <Button size="s" onClick={() => setDrawer(true)}>Case record</Button>
          </div>
        </Specimen>
      </Specimens>

      {modal === "close" && (
        <Modal
          title="Close reception now?"
          onClose={() => setModal(null)}
          footer={
            <>
              <Button variant="ghost" onClick={() => setModal(null)}>Cancel</Button>
              <Button variant="ink" onClick={() => setModal(null)}>Compare the 2 replies</Button>
            </>
          }
        >
          <p className="qx-plain" style={{ margin: 0 }}>
            Compare the 2 replies received (of 4 invited)? Suppliers who have not answered are left out. You can still add a quote or invite more suppliers later.
          </p>
        </Modal>
      )}
      {modal === "reject" && (
        <Modal
          title="Reject the RFQ?"
          onClose={() => setModal(null)}
          footer={
            <>
              <Button variant="ghost" onClick={() => setModal(null)}>Cancel</Button>
              <Button variant="bad" onClick={() => setModal(null)}>Reject and close the case</Button>
            </>
          }
        >
          <span className="qx-meta" style={{ fontSize: 13 }}>This closes the case for good. Nothing is sent to the suppliers.</span>
          <TextArea label="Reason" note="Optional" placeholder="Why? It goes to the case record." />
        </Modal>
      )}
      {drawer && (
        <Drawer
          label="Case record"
          title="Case record"
          onClose={() => setDrawer(false)}
          toolbar={<Tabs label="Sections" value={tab} onChange={setTab} items={[{ key: "timeline", label: "Timeline", count: 4 }, { key: "request", label: "Request" }]} />}
        >
          {tab === "timeline" ? (
            <Timeline
              events={[
                { key: "1", when: "14:05", mark: "you", title: "RFQ approved", detail: "Alexis Rivera" },
                { key: "2", when: "14:06", mark: "agent", title: "RFQ sent to suppliers" },
                { key: "3", when: "15:20", mark: "bad", title: "Email failed", detail: "Distribuidora Ruiz" },
                { key: "4", when: "14 Dec", mark: "hollow", title: "Quote reception closes" },
              ]}
            />
          ) : (
            <KeyValue items={[{ label: "Request ID", value: "PR-26-9302" }, { label: "From", value: "Ana López · Plant 02" }]} />
          )}
        </Drawer>
      )}
    </Group>
  );
}
