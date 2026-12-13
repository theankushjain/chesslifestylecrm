import { useEffect, useState } from "react";
import { useParams, Link, useNavigate } from "react-router-dom";
import { api, formatApiError } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "@/components/ui/alert-dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { ArrowLeft, Phone, CheckCircle2, XCircle, Clock, Calendar, Pencil, Trash2, Cake, Copy, Building2, Plus, FileText, ChevronDown, ChevronRight, BookOpen, ExternalLink } from "lucide-react";
import { toast } from "sonner";
import { useAuth } from "@/context/AuthContext";
import { WhatsappIcon } from "@/components/crm/WhatsappIcon";
import { openWhatsapp, studentReminderMessage, studentBirthdayMessage, studentPortalCredentialsMessage, ageFromDob, nextBirthdayDays } from "@/lib/whatsapp";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import LearningProgressTab from "./LearningProgressTab";
import { MarkPaidDialog } from "@/components/crm/MarkPaidDialog";
import { AddFeeDialog } from "@/components/crm/AddFeeDialog";
import { GenerateInvoiceDialog } from "@/components/crm/GenerateInvoiceDialog";

const LEVELS = ["Beginner", "Intermediate", "Advanced"];

const STATUS_ICONS = {
  present: { icon: CheckCircle2, color: "text-success" },
  absent: { icon: XCircle, color: "text-destructive" },
  late: { icon: Clock, color: "text-warning" },
};

export default function StudentDetail() {
  const { id } = useParams();
  const nav = useNavigate();
  const { user } = useAuth();
  const [student, setStudent] = useState(null);
  const [attendance, setAttendance] = useState([]);
  const [payments, setPayments] = useState([]);
  const [editOpen, setEditOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [accountOpen, setAccountOpen] = useState(false);
  const [paymentToMark, setPaymentToMark] = useState(null);
  const [addFeeOpen, setAddFeeOpen] = useState(false);
  const [invoiceOpen, setInvoiceOpen] = useState(false);
  const [attendanceDate, setAttendanceDate] = useState(new Date().toISOString().slice(0, 10));
  const [expandedTopics, setExpandedTopics] = useState({});
  const canEdit = user.role === "admin" || user.role === "staff";
  const canDelete = user.role === "admin";

  const load = async () => {
    const [s, a, p] = await Promise.all([
      api.get(`/students/${id}`),
      api.get(`/attendance?student_id=${id}`),
      api.get(`/payments?student_id=${id}`),
    ]);
    setStudent(s.data);
    setAttendance(a.data);
    setPayments(p.data);
  };
  useEffect(() => { load(); }, [id]);

  const markAttendance = async (status) => {
    try {
      await api.post("/attendance", { student_id: id, date: attendanceDate, status, topic: "Class" });
      const isToday = attendanceDate === new Date().toISOString().slice(0, 10);
      toast.success(`Marked ${status} for ${isToday ? "today" : attendanceDate}`);
      load();
    } catch (e) { toast.error(formatApiError(e)); }
  };

  const markPaid = async (pid) => {
    try {
      await api.patch(`/payments/${pid}`, { status: "paid", method: "UPI" });
      toast.success("Payment marked paid");
      load();
    } catch (e) { toast.error(formatApiError(e)); }
  };

  const handleDelete = async () => {
    try {
      await api.delete(`/students/${id}`);
      toast.success("Student deleted");
      nav("/students");
    } catch (e) { toast.error(formatApiError(e)); }
  };

  const deletePayment = async (pid) => {
    if (!confirm("Are you sure you want to delete this payment record?")) return;
    try {
      await api.delete(`/payments/${pid}`);
      toast.success("Payment deleted");
      load();
    } catch (e) { toast.error(formatApiError(e)); }
  };

  if (!student) return <div className="p-8 text-sm text-muted-foreground">Loading...</div>;

  return (
    <div className="p-4 md:p-8 max-w-4xl mx-auto animate-fade-in">
      <button onClick={() => nav(-1)} className="flex items-center gap-1.5 text-xs uppercase tracking-widest text-muted-foreground hover:text-foreground mb-4" data-testid="back-btn">
        <ArrowLeft className="w-3.5 h-3.5" /> Back
      </button>

      <div className="bg-white border border-border/40 shadow-sm rounded-xl p-6 mb-6">
        <div className="flex items-start gap-4">
          <div className="w-16 h-16 bg-primary text-primary-foreground flex items-center justify-center font-serif text-3xl">
            {student.name[0]}
          </div>
          <div className="flex-1">
            <div className="flex items-center gap-2 mb-1 flex-wrap">
              <div className="label-over !mb-0">{student.level}</div>
              {student.institute_name && (
                <Link
                  to={`/institutes/${student.institute_id}`}
                  className="inline-flex items-center gap-1 text-[11px] font-medium px-2.5 py-0.5 rounded-full bg-blue-50 text-blue-700 border border-blue-200 hover:bg-blue-100 transition-colors"
                >
                  <Building2 className="w-3 h-3" />
                  {student.institute_name}
                </Link>
              )}
              {Array.isArray(student.tags) && student.tags.map((t, i) => (
                <span key={i} className="text-[10px] uppercase tracking-widest px-1.5 py-0.5 bg-primary/10 text-primary font-semibold rounded">{t}</span>
              ))}
            </div>
            <h1 className="text-3xl font-serif" data-testid="student-name">{student.name}</h1>
            <div className="mt-2 text-sm text-muted-foreground space-y-0.5">
              <div>{student.phone || "no phone"}</div>
              <div>Parent: {student.parent_name || "—"} · {student.parent_phone || "—"}</div>
              {(user?.role === "admin" || user?.role === "institute") && (student.fee_amount || student.monthly_fee) ? (
                <div className="bg-secondary/30 p-4 mt-2 border border-border/40 rounded-xl space-y-3">
                  <div className="label-over text-muted-foreground">Fee Details</div>
                  <div className="font-mono">₹{student.fee_amount || student.monthly_fee}/{student.fee_type === "per_class" ? "class" : "month"}</div>
                </div>
              ) : null}
              {(student.school || student.grade) && (
                <div>School: {student.school || "—"} {student.grade ? `(${student.grade})` : ""}</div>
              )}
              {(student.father_occupation || student.mother_occupation) && (
                <div>
                  Parents Profession: {student.father_occupation ? `Father: ${student.father_occupation}` : ""}
                  {student.father_occupation && student.mother_occupation ? " | " : ""}
                  {student.mother_occupation ? `Mother: ${student.mother_occupation}` : ""}
                </div>
              )}
              {student.hobby && (
                <div>Hobbies: {student.hobby}</div>
              )}
              {(student.lichess_username || student.chesscom_username) && (
                <div className="flex items-center gap-2 flex-wrap pt-1">
                  {student.lichess_username && (
                    <a
                      href={`https://lichess.org/@/${encodeURIComponent(student.lichess_username.trim())}`}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 text-xs font-medium px-2.5 py-1 rounded-lg bg-secondary/70 border border-border/60 text-foreground hover:border-primary/40 hover:text-primary transition-colors"
                      data-testid="student-lichess-link"
                    >
                      <span>Lichess: <strong>{student.lichess_username}</strong></span>
                      <ExternalLink className="w-3 h-3 opacity-60" />
                    </a>
                  )}
                  {student.chesscom_username && (
                    <a
                      href={`https://www.chess.com/member/${encodeURIComponent(student.chesscom_username.trim())}`}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 text-xs font-medium px-2.5 py-1 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-800 hover:bg-emerald-100 transition-colors"
                      data-testid="student-chesscom-link"
                    >
                      <span>Chess.com: <strong>{student.chesscom_username}</strong></span>
                      <ExternalLink className="w-3 h-3 opacity-60" />
                    </a>
                  )}
                </div>
              )}

              {student.dob && (
                <div className="flex items-center gap-1.5 pt-1">
                  <Cake className="w-3.5 h-3.5 text-brand" />
                  <span>{new Date(student.dob).toLocaleDateString(undefined, { day: 'numeric', month: 'long', year: 'numeric' })}
                    {ageFromDob(student.dob) !== null && ` · ${ageFromDob(student.dob)} yrs`}
                    {(() => {
                      const d = nextBirthdayDays(student.dob);
                      if (d === null) return null;
                      if (d === 0) return <span className="ml-2 text-[10px] uppercase tracking-widest bg-brand text-white px-1.5 py-0.5">Today!</span>;
                      if (d <= 7) return <span className="ml-2 text-[10px] uppercase tracking-widest bg-warning text-white px-1.5 py-0.5">In {d}d</span>;
                      return null;
                    })()}
                  </span>
                </div>
              )}
            </div>
          </div>
          <div className="flex flex-col gap-2">
            {student.phone && (
              <a href={`tel:${student.phone}`} className="p-3 border border-border/40 shadow-sm rounded-xl hover:bg-secondary" data-testid="student-call-btn">
                <Phone className="w-4 h-4" />
              </a>
            )}
            {(student.parent_phone || student.phone) && (
              <button
                onClick={() => {
                  const unpaid = payments.find((p) => p.status !== "paid");
                  const daysToBday = nextBirthdayDays(student.dob);
                  const msg = daysToBday === 0
                    ? studentBirthdayMessage(student)
                    : studentReminderMessage(student, unpaid);
                  const ok = openWhatsapp(student.parent_phone || student.phone, msg);
                  if (!ok) toast.error("No valid phone number");
                }}
                data-testid="student-whatsapp-btn"
                title={nextBirthdayDays(student.dob) === 0 ? "Send birthday wish" : "Send WhatsApp reminder"}
                className="p-3 border border-border/40 shadow-sm rounded-xl text-[#25D366] hover:bg-[#25D366]/10">
                <WhatsappIcon className="w-4 h-4" />
              </button>
            )}
            {canEdit && (
               <div className="flex flex-col sm:flex-row gap-2 w-full md:w-auto flex-wrap justify-end">
              <Button variant="outline" onClick={() => {
                const url = `${window.location.origin}/student-form/${id}`;
                navigator.clipboard.writeText(url);
                toast.success("Form link copied!");
              }} className="rounded-xl w-full sm:flex-1 md:flex-none">
                <Copy className="w-4 h-4 mr-2" /> Copy Form Link
              </Button>
              <Button variant="outline" onClick={() => setAccountOpen(true)} className="rounded-xl w-full sm:flex-1 md:flex-none">
                {student.has_account ? "Portal Account" : "Create Account"}
              </Button>
              <Button onClick={() => setEditOpen(true)} className="rounded-xl w-full sm:flex-1 md:flex-none">
                <Pencil className="w-4 h-4 mr-2" /> Edit
              </Button>
            </div>)}
            {canDelete && (
              <button onClick={() => setDeleteOpen(true)} data-testid="student-delete-btn"
                className="p-3 border border-border/40 shadow-sm rounded-xl hover:bg-destructive hover:text-destructive-foreground" title="Delete">
                <Trash2 className="w-4 h-4" />
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Edit dialog */}
      <Dialog open={editOpen} onOpenChange={setEditOpen}>
        <StudentEditDialog student={student} onSaved={() => { setEditOpen(false); load(); }} />
      </Dialog>

      {/* Delete confirmation */}
      <AlertDialog open={deleteOpen} onOpenChange={setDeleteOpen}>
        <AlertDialogContent className="rounded-xl">
          <AlertDialogHeader>
            <AlertDialogTitle className="font-serif text-2xl">Delete this student?</AlertDialogTitle>
            <AlertDialogDescription>
              This will permanently remove <strong>{student.name}</strong> along with the ability to view their records here. This cannot be undone.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel className="rounded-xl" data-testid="student-delete-cancel">Cancel</AlertDialogCancel>
            <AlertDialogAction onClick={handleDelete} data-testid="student-delete-confirm"
              className="rounded-xl bg-destructive text-destructive-foreground hover:bg-destructive/90">
              Delete
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      {/* Create Account Dialog */}
      <Dialog open={accountOpen} onOpenChange={setAccountOpen}>
        <StudentAccountDialog student={student} onSaved={() => { setAccountOpen(false); load(); }} />
      </Dialog>

      <Tabs defaultValue="overview" className="w-full">
        <TabsList className="w-full justify-start rounded-xl border-b border-border/60 bg-transparent p-0 mb-6 h-auto">
          <TabsTrigger value="overview" className="rounded-xl py-3 px-6 data-[state=active]:border-b-2 data-[state=active]:border-primary data-[state=active]:shadow-none font-serif text-lg">
            Overview
          </TabsTrigger>
          <TabsTrigger value="progress" className="rounded-xl py-3 px-6 data-[state=active]:border-b-2 data-[state=active]:border-primary data-[state=active]:shadow-none font-serif text-lg">
            Learning Progress
          </TabsTrigger>
        </TabsList>
        
        <TabsContent value="overview" className="m-0 space-y-6">
          {/* Quick attendance */}
          <div>
            <div className="flex items-center justify-between mb-2 gap-3 flex-wrap">
              <div className="label-over !mb-0">Mark attendance</div>
              <Input
                type="date"
                value={attendanceDate}
                max={new Date().toISOString().slice(0, 10)}
                onChange={(e) => setAttendanceDate(e.target.value)}
                data-testid="attendance-date-picker"
                className="rounded-xl w-auto"
              />
            </div>
            <div className="grid grid-cols-3 gap-2">
              <Button onClick={() => markAttendance("present")} data-testid="mark-present" className="rounded-xl bg-success hover:bg-success/90">Present</Button>
              <Button onClick={() => markAttendance("absent")} data-testid="mark-absent" variant="destructive" className="rounded-xl">Absent</Button>
              <Button onClick={() => markAttendance("late")} data-testid="mark-late" className="rounded-xl bg-warning hover:bg-warning/90 text-white">Late</Button>
            </div>
          </div>

          {/* Payments - visible to admin and institute */}
          {(user?.role === "admin" || user?.role === "institute") && (
            <div>
              <div className="flex items-center justify-between mb-2">
                <div className="label-over !mb-0">Fees</div>
                {canEdit && (
                  <div className="flex items-center gap-2">
                    <Button size="sm" variant="outline" onClick={() => setInvoiceOpen(true)} className="rounded-xl h-7 text-xs" data-testid="generate-invoice-open-btn">
                      <FileText className="w-3.5 h-3.5 mr-1" /> Invoice
                    </Button>
                    <Button size="sm" variant="outline" onClick={() => setAddFeeOpen(true)} className="rounded-xl h-7 text-xs">
                      <Plus className="w-3.5 h-3.5 mr-1" /> Add Fee
                    </Button>
                  </div>
                )}
              </div>
              <div className="bg-white border border-border/40 shadow-sm rounded-xl divide-y divide-border/60">
                {payments.map((p) => (
                  <div key={p.id} className="flex items-center justify-between p-4">
                    <div>
                      <div className="text-sm font-medium">{monthName(p.month)} {p.year}</div>
                      <div className="text-xs text-muted-foreground font-mono">₹{p.amount} · {p.status}</div>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      {p.status !== "paid" ? (
                        <Button size="sm" variant="outline" onClick={() => setPaymentToMark(p)} data-testid={`mark-paid-${p.id}`} className="rounded-xl">Mark paid</Button>
                      ) : (
                        <span className="text-xs text-success uppercase tracking-widest">Paid {p.method ? `(${p.method})` : ""}</span>
                      )}
                      <button onClick={() => deletePayment(p.id)} className="p-2 text-destructive hover:bg-destructive/10 border border-transparent hover:border-destructive/30" title="Delete">
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  </div>
                ))}
                {payments.length === 0 && <div className="p-4 text-sm text-muted-foreground">No fee records.</div>}
              </div>
            </div>
          )}

          {/* Attendance history */}
          <div>
            <div className="flex items-center justify-between mb-2">
              <div className="label-over !mb-0">Attendance (recent)</div>
              <Link to="/attendance" className="text-xs uppercase tracking-widest text-primary hover:underline">
                View Report
              </Link>
            </div>
            <div className="bg-white border border-border/40 shadow-sm rounded-xl divide-y divide-border/60">
              {attendance.slice(0, 10).map((a) => {
                const Icon = STATUS_ICONS[a.status]?.icon || Clock;
                const color = STATUS_ICONS[a.status]?.color || "";
                const rawTopics = (Array.isArray(a.topics) && a.topics.length > 0)
                  ? a.topics
                  : (a.topic ? a.topic.split(",").map((t) => t.trim()).filter(Boolean) : []);
                const topics = rawTopics.filter((t) => t && t !== "Class");
                const isExpanded = !!expandedTopics[a.id];
                return (
                  <div key={a.id} className="p-3">
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-3 min-w-0">
                        <Icon className={`w-4 h-4 ${color} shrink-0`} />
                        <div className="min-w-0">
                          <div className="text-sm font-medium">{a.date}</div>
                          {topics.length > 0 ? (
                            <button
                              type="button"
                              onClick={() => setExpandedTopics((prev) => ({ ...prev, [a.id]: !prev[a.id] }))}
                              data-testid={`toggle-topics-${a.id}`}
                              className="mt-0.5 inline-flex items-center gap-1 text-xs text-primary hover:underline font-medium"
                            >
                              {isExpanded ? (
                                <ChevronDown className="w-3.5 h-3.5 shrink-0" />
                              ) : (
                                <ChevronRight className="w-3.5 h-3.5 shrink-0" />
                              )}
                              <BookOpen className="w-3 h-3 shrink-0" />
                              <span>
                                {isExpanded ? "Hide" : "Show"} {topics.length} {topics.length === 1 ? "topic" : "topics"} covered
                              </span>
                            </button>
                          ) : (
                            <div className="text-xs text-muted-foreground">—</div>
                          )}
                        </div>
                      </div>
                      <span className="text-xs uppercase tracking-widest shrink-0">{a.status}</span>
                    </div>

                    {isExpanded && topics.length > 0 && (
                      <ul className="mt-2.5 ml-7 space-y-1.5 border-l-2 border-primary/20 pl-3">
                        {topics.map((topic, idx) => (
                          <li
                            key={idx}
                            className="text-xs text-foreground bg-secondary/40 border border-border/40 rounded-lg px-2.5 py-1.5"
                          >
                            {topic}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                );
              })}
              {attendance.length === 0 && <div className="p-4 text-sm text-muted-foreground">No records.</div>}
            </div>
          </div>
        </TabsContent>

        <TabsContent value="progress" className="m-0">
          <LearningProgressTab student={student} />
        </TabsContent>
      </Tabs>

      {user?.role === "admin" && (
        <>
          <MarkPaidDialog
            open={!!paymentToMark}
            onOpenChange={(isOpen) => { if (!isOpen) setPaymentToMark(null); }}
            payment={paymentToMark}
            studentName={student?.name || "Student"}
            onSuccess={load}
          />

          <AddFeeDialog
            open={addFeeOpen}
            onOpenChange={setAddFeeOpen}
            students={student ? [student] : []}
            existingPayments={payments}
            initialStudentId={student?.id}
            onSuccess={load}
          />

          <GenerateInvoiceDialog
            open={invoiceOpen}
            onOpenChange={setInvoiceOpen}
            student={student}
          />
        </>
      )}
    </div>
  );
}

const monthName = (m) => ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"][m-1];

function StudentEditDialog({ student, onSaved }) {
  const { user } = useAuth();
  const [institutes, setInstitutes] = useState([]);
  useEffect(() => {
    api.get("/institutes").then((res) => setInstitutes(res.data)).catch(() => {});
  }, []);

  const [form, setForm] = useState({
    name: student.name, email: student.email || "", phone: student.phone || "",
    parent_name: student.parent_name || "", parent_phone: student.parent_phone || "",
    level: student.level, monthly_fee: student.monthly_fee || 0,
    fee_type: student.fee_type || "monthly", fee_amount: student.fee_amount || student.monthly_fee || 0,
    notes: student.notes || "", status: student.status || "active",
    dob: student.dob || "", tags: student.tags || [],
    grade: student.grade || "", school: student.school || "",
    father_occupation: student.father_occupation || "",
    mother_occupation: student.mother_occupation || "",
    hobby: student.hobby || "",
    lichess_username: student.lichess_username || "",
    chesscom_username: student.chesscom_username || "",
    institute_id: student.institute_id || "",
    institute_name: student.institute_name || "",
  });
  const [tagsStr, setTagsStr] = useState((Array.isArray(student.tags) ? student.tags : []).join(", "));
  const [saving, setSaving] = useState(false);

  const save = async () => {
    setSaving(true);
    try {
      const payload = {
        ...form,
        tags: tagsStr.split(",").map(t => t.trim()).filter(Boolean)
      };
      await api.patch(`/students/${student.id}`, payload);
      toast.success("Student updated");
      onSaved();
    } catch (e) { toast.error(formatApiError(e)); }
    finally { setSaving(false); }
  };

  return (
    <DialogContent className="rounded-xl max-w-lg max-h-[90vh] overflow-y-auto">
      <DialogHeader>
        <DialogTitle className="font-serif text-2xl">Edit student</DialogTitle>
      </DialogHeader>
      <div className="space-y-3">
        <div>
          <Label className="text-xs uppercase tracking-widest">Name</Label>
          <Input data-testid="student-edit-name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className="rounded-xl" />
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <Label className="text-xs uppercase tracking-widest">Phone</Label>
            <Input data-testid="student-edit-phone" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} className="rounded-xl" />
          </div>
          <div>
            <Label className="text-xs uppercase tracking-widest">Level</Label>
            <Select value={form.level} onValueChange={(v) => setForm({ ...form, level: v })}>
              <SelectTrigger className="rounded-xl"><SelectValue /></SelectTrigger>
              <SelectContent>{LEVELS.map((l) => <SelectItem key={l} value={l}>{l}</SelectItem>)}</SelectContent>
            </Select>
          </div>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <Label className="text-xs uppercase tracking-widest">Parent name</Label>
            <Input value={form.parent_name} onChange={(e) => setForm({ ...form, parent_name: e.target.value })} className="rounded-xl" />
          </div>
          <div>
            <Label className="text-xs uppercase tracking-widest">Parent phone</Label>
            <Input value={form.parent_phone} onChange={(e) => setForm({ ...form, parent_phone: e.target.value })} className="rounded-xl" />
          </div>
        </div>
        <div>
          <Label className="text-xs uppercase tracking-widest font-semibold">Institute / Campus</Label>
          <Select
            value={form.institute_id || "none"}
            onValueChange={(v) => {
              const inst = institutes.find((i) => i.id === v);
              setForm({
                ...form,
                institute_id: v === "none" ? null : v,
                institute_name: inst ? inst.name : "",
              });
            }}
          >
            <SelectTrigger className="rounded-xl mt-1">
              <SelectValue placeholder="Direct / No Institute" />
            </SelectTrigger>
            <SelectContent className="rounded-xl">
              <SelectItem value="none">Direct / No Institute</SelectItem>
              {institutes.map((i) => (
                <SelectItem key={i.id} value={i.id}>
                  {i.name} ({i.type})
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <Label className="text-xs uppercase tracking-widest">School</Label>
            <Input value={form.school} onChange={(e) => setForm({ ...form, school: e.target.value })} className="rounded-xl" />
          </div>
          <div>
            <Label className="text-xs uppercase tracking-widest">Grade/Class</Label>
            <Input value={form.grade} onChange={(e) => setForm({ ...form, grade: e.target.value })} className="rounded-xl" />
          </div>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <Label className="text-xs uppercase tracking-widest">Father's Profession</Label>
            <Input value={form.father_occupation} onChange={(e) => setForm({ ...form, father_occupation: e.target.value })} className="rounded-xl" />
          </div>
          <div>
            <Label className="text-xs uppercase tracking-widest">Mother's Profession</Label>
            <Input value={form.mother_occupation} onChange={(e) => setForm({ ...form, mother_occupation: e.target.value })} className="rounded-xl" />
          </div>
        </div>
        <div>
          <Label className="text-xs uppercase tracking-widest">Hobbies</Label>
          <Input value={form.hobby} onChange={(e) => setForm({ ...form, hobby: e.target.value })} className="rounded-xl" />
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <Label className="text-xs uppercase tracking-widest">Lichess Username</Label>
            <Input
              data-testid="student-edit-lichess"
              placeholder="e.g. magnus"
              value={form.lichess_username}
              onChange={(e) => setForm({ ...form, lichess_username: e.target.value })}
              className="rounded-xl"
            />
          </div>
          <div>
            <Label className="text-xs uppercase tracking-widest">Chess.com Username</Label>
            <Input
              data-testid="student-edit-chesscom"
              placeholder="e.g. hikaru"
              value={form.chesscom_username}
              onChange={(e) => setForm({ ...form, chesscom_username: e.target.value })}
              className="rounded-xl"
            />
          </div>
        </div>
        {user?.role === "admin" ? (
          <div className="grid grid-cols-3 gap-3">
            <div>
              <Label className="text-xs uppercase tracking-widest">Fee Type</Label>
              <Select value={form.fee_type} onValueChange={(v) => setForm({ ...form, fee_type: v })}>
                <SelectTrigger className="rounded-xl"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="monthly">Monthly</SelectItem>
                  <SelectItem value="per_class">Per Class</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div>
              <Label className="text-xs uppercase tracking-widest">Fee Amount (₹)</Label>
              <Input type="number" data-testid="student-edit-fee" value={form.fee_amount} onChange={(e) => setForm({ ...form, fee_amount: Number(e.target.value) })} className="rounded-xl" />
            </div>
            <div>
              <Label className="text-xs uppercase tracking-widest">Status</Label>
              <Select value={form.status} onValueChange={(v) => setForm({ ...form, status: v })}>
                <SelectTrigger className="rounded-xl"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="active">Active</SelectItem>
                  <SelectItem value="on hold">On Hold</SelectItem>
                  <SelectItem value="inactive">Inactive</SelectItem>
                  <SelectItem value="graduated">Graduated</SelectItem>
                  <SelectItem value="exited">Exited</SelectItem>
                </SelectContent>
              </Select>
            </div>
          </div>
        ) : (
          <div>
            <Label className="text-xs uppercase tracking-widest">Status</Label>
            <Select value={form.status} onValueChange={(v) => setForm({ ...form, status: v })}>
              <SelectTrigger className="rounded-xl"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="active">Active</SelectItem>
                <SelectItem value="on hold">On Hold</SelectItem>
                <SelectItem value="inactive">Inactive</SelectItem>
                <SelectItem value="graduated">Graduated</SelectItem>
                <SelectItem value="exited">Exited</SelectItem>
              </SelectContent>
            </Select>
          </div>
        )}
        <div>
          <Label className="text-xs uppercase tracking-widest">Notes</Label>
          <Textarea value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} className="rounded-xl" rows={3} />
        </div>
        <div>
          <Label className="text-xs uppercase tracking-widest">Date of birth</Label>
          <Input type="date" data-testid="student-edit-dob" value={form.dob || ""} onChange={(e) => setForm({ ...form, dob: e.target.value })} className="rounded-xl" />
        </div>
        <div>
          <Label className="text-xs uppercase tracking-widest">Tags (comma-separated)</Label>
          <Input value={tagsStr} onChange={(e) => setTagsStr(e.target.value)} placeholder="e.g. VIP, sibling, tournament" className="rounded-xl" />
        </div>
      </div>
      <DialogFooter>
        <Button onClick={save} disabled={saving || !form.name} data-testid="student-edit-save" className="rounded-xl">
          {saving ? "Saving..." : "Save changes"}
        </Button>
      </DialogFooter>
    </DialogContent>
  );
}

function StudentAccountDialog({ student, onSaved }) {
  const [form, setForm] = useState({
    email: student?.account_email || student?.email || "",
    password: Math.random().toString(36).slice(-8)
  });
  const [saving, setSaving] = useState(false);
  const [created, setCreated] = useState(false);

  useEffect(() => {
    setForm({
      email: student?.account_email || student?.email || "",
      password: Math.random().toString(36).slice(-8)
    });
    setCreated(false);
  }, [student]);

  const hasExistingAccount = Boolean(student?.has_account);

  const createAccount = async () => {
    setSaving(true);
    try {
      const studentId = student?.id || student?._id;
      await api.post(`/students/${studentId}/account`, form);
      toast.success(hasExistingAccount ? "Account updated successfully!" : "Account created successfully!");
      setCreated(true);
    } catch (e) {
      toast.error(formatApiError(e));
    } finally {
      setSaving(false);
    }
  };

  const handleWhatsapp = () => {
    const msg = studentPortalCredentialsMessage(student, form.email, form.password);
    openWhatsapp(student.parent_phone || student.phone, msg);
    onSaved();
  };

  if (created) {
    return (
      <DialogContent className="rounded-xl max-w-sm">
        <DialogHeader>
          <DialogTitle className="font-serif text-2xl">
            {hasExistingAccount ? "Account Updated" : "Account Created"}
          </DialogTitle>
        </DialogHeader>
        <div className="py-4 space-y-4">
          <p className="text-sm text-muted-foreground">
            The portal account has been successfully {hasExistingAccount ? "updated" : "created"}. You can now share the credentials with the parent.
          </p>
          <div className="bg-muted p-3 text-sm font-mono rounded">
            <div>Email: {form.email}</div>
            <div>Password: {form.password}</div>
          </div>
        </div>
        <DialogFooter className="flex-col gap-2">
          <Button onClick={handleWhatsapp} className="rounded-xl w-full bg-[#25D366] hover:bg-[#25D366]/90 text-white">
            <WhatsappIcon className="w-4 h-4 mr-2" /> Share via WhatsApp
          </Button>
          <Button variant="outline" onClick={onSaved} className="rounded-xl w-full">Close</Button>
        </DialogFooter>
      </DialogContent>
    );
  }

  return (
    <DialogContent className="rounded-xl max-w-sm">
      <DialogHeader>
        <DialogTitle className="font-serif text-2xl">
          {hasExistingAccount ? "Portal Account" : "Create Portal Account"}
        </DialogTitle>
      </DialogHeader>
      <div className="space-y-4 py-2">
        {hasExistingAccount && (
          <p className="text-xs text-muted-foreground bg-muted p-2 rounded">
            An active portal account already exists. Saving will update the login email and reset the password.
          </p>
        )}
        <div>
          <Label className="text-xs uppercase tracking-widest">Email (Login ID)</Label>
          <Input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} className="rounded-xl mt-1" />
        </div>
        <div>
          <Label className="text-xs uppercase tracking-widest">Password</Label>
          <Input value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} className="rounded-xl mt-1" />
          <p className="text-xs text-muted-foreground mt-1">A secure password has been auto-generated.</p>
        </div>
      </div>
      <DialogFooter>
        <Button onClick={createAccount} disabled={saving || !form.email || !form.password} className="rounded-xl w-full">
          {saving ? (hasExistingAccount ? "Saving..." : "Creating...") : (hasExistingAccount ? "Update Account Credentials" : "Create Account")}
        </Button>
      </DialogFooter>
    </DialogContent>
  );
}
