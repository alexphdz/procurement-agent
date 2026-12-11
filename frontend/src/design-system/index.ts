// The QUOMP design system for the buyer UI. Screens import from here only; they never write the
// design system's q-/qx- classes by hand. Styles: import "./design-system/styles.css" once.

export * as format from "./format";
export { cx } from "./cx";
export { Icon, type IconName } from "./components/Icon";
export { Logo } from "./components/Logo";
export { Button, LinkButton, IconButton, Pill, Tabs, type ButtonVariant, type TabItem } from "./components/actions";
export { Situation, StateMark, Strip, Pulse, Flag, Notes, type SituationKind, type StateKind, type Note } from "./components/status";
export { AgentField, AGENT_PATTERNS, type AgentState } from "./components/agent";
export { AgentOrb, Blink, Dots, LoadLine, Skeleton } from "./components/loading";
export { ProgressSteps, StepLabels, stepSummary, stepClass, BUYER_STEPS, type Step, type StepStatus } from "./components/progress";
export {
  Readout, Gauge, TickBar, Seg, PipelineTicks, CompareBars, Big, Amount, Figure, Table, KeyValue, Missing, Id,
  type Column, type CompareRow, type SegKind, type TickKind,
} from "./components/data";
export { Card, Tile, PanelRow, Avatar, Timeline, type TimelineEvent, type TimelineMark } from "./components/surfaces";
export { MailPreview, FileChip, PlainText, type MailFile } from "./components/mail";
export { FormField, TextInput, TextArea, Select, Checkbox, DropZone, UnderlineField, fileSize } from "./components/forms";
export { ToastProvider, Toast, useToast, Modal, Drawer, Menu, type MenuItem, type ToastKind, type ToastAction } from "./components/overlays";
export { AppShell, Rail, TopBar, AgentAddress, EmailMode, Offline, type Member, type Section } from "./components/shell";
export { Bubble, Answer, ProposalCard, type ProposalStatus } from "./components/assistant";
