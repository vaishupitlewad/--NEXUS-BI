import React, { useState } from "react";
import {
  LayoutDashboard, Database, BrainCircuit, ChartNoAxesCombined,
  Upload, FileText, LogOut, Menu, X, TrendingUp, Rows3,
  Columns3, AlertTriangle, Sparkles, Send, RefreshCw
} from "lucide-react";
import {
  ResponsiveContainer, LineChart, Line, BarChart, Bar,
  XAxis, YAxis, Tooltip, CartesianGrid
} from "recharts";
import "./App.css";

const API = "http://127.0.0.1:8000";

type Analysis = {
  rows:number; columns:number; missing_values:number; duplicate_rows:number;
  column_names:string[]; numeric_columns:string[];
  statistics:Record<string,{mean:number;min:number;max:number;sum:number}>;
  chart:{labels:string[];series:Record<string,number[]>};
  preview:Record<string,string>[];
};

export default function App() {
  const [token,setToken] = useState(localStorage.getItem("nexus_token") || "");
  const [user,setUser] = useState(JSON.parse(localStorage.getItem("nexus_user") || "null"));
  const [authMode,setAuthMode] = useState("login");
  const [name,setName] = useState("");
  const [email,setEmail] = useState("");
  const [password,setPassword] = useState("");
  const [page,setPage] = useState("Dashboard");
  const [dataset,setDataset] = useState("");
  const [filename,setFilename] = useState("");
  const [analysis,setAnalysis] = useState<Analysis|null>(null);
  const [question,setQuestion] = useState("");
  const [answer,setAnswer] = useState("");
  const [forecast,setForecast] = useState<any>(null);
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState("");

  async function request(path:string, options:any={}) {
    const res = await fetch(API+path,{
      ...options,
      headers:{
        ...(options.body instanceof FormData ? {} : {"Content-Type":"application/json"}),
        ...(token ? {Authorization:"Bearer "+token}:{}),
        ...options.headers
      }
    });
    const data = await res.json();
    if(!res.ok) throw new Error(data.detail || "Request failed");
    return data;
  }

  async function authenticate(e:React.FormEvent) {
    e.preventDefault(); setError(""); setBusy(true);
    try {
      const path=authMode==="login" ? "/api/login" : "/api/register";
      const body=authMode==="login" ? {email,password} : {name,email,password};
      const data=await request(path,{method:"POST",body:JSON.stringify(body)});
      if(authMode==="register") {
        setAuthMode("login");
        setError("Account created. Please login.");
      } else {
        setToken(data.token); setUser(data.user);
        localStorage.setItem("nexus_token",data.token);
        localStorage.setItem("nexus_user",JSON.stringify(data.user));
      }
    } catch(err:any){setError(err.message);}
    finally{setBusy(false);}
  }

  async function logout() {
    try { await request("/api/logout",{method:"POST"}); } catch {}
    localStorage.removeItem("nexus_token");
    localStorage.removeItem("nexus_user");
    setToken(""); setUser(null); setAnalysis(null); setDataset("");
  }

  async function uploadFile(file?:File) {
    if(!file)return;
    setBusy(true); setError(""); setForecast(null);
    try {
      const form=new FormData(); form.append("file",file);
      const data=await request("/api/upload",{method:"POST",body:form});
      setDataset(data.dataset_id); setFilename(data.filename);
      const result=await request("/api/analyze/"+data.dataset_id);
      setAnalysis(result); setPage("Analytics");
    } catch(err:any){setError(err.message);}
    finally{setBusy(false);}
  }

  async function refreshAnalysis() {
    if(!dataset)return;
    setBusy(true);
    try {setAnalysis(await request("/api/analyze/"+dataset));}
    catch(err:any){setError(err.message);}
    finally{setBusy(false);}
  }

  async function askAI(e:React.FormEvent) {
    e.preventDefault();
    if(!dataset || !question.trim())return;
    setBusy(true);setAnswer("");setError("");
    try {
      const data=await request("/api/ask/"+dataset,{
        method:"POST",body:JSON.stringify({question})
      });
      setAnswer(data.answer);
    } catch(err:any){setError(err.message);}
    finally{setBusy(false);}
  }

  async function getForecast() {
    if(!dataset)return;
    setBusy(true);setError("");
    try {setForecast(await request("/api/forecast/"+dataset));}
    catch(err:any){setError(err.message);}
    finally{setBusy(false);}
  }

  async function downloadReport() {
    try {
      const res=await fetch(API+"/api/report/"+dataset,{
        headers:{Authorization:"Bearer "+token}
      });
      if(!res.ok)throw new Error("Report generation failed");
      const blob=await res.blob();
      const url=URL.createObjectURL(blob);
      const a=document.createElement("a");
      a.href=url;a.download="nexus-bi-report.pdf";a.click();
      URL.revokeObjectURL(url);
    } catch(err:any){setError(err.message);}
  }

  if(!token) return (
    <div className="auth-screen">
      <div className="auth-card">
        <div className="brand-mark"><BrainCircuit size={30}/></div>
        <h1>NEXUS <span>BI</span></h1>
        <p className="muted">AI-Powered Business Intelligence Platform</p>
        <h2>{authMode==="login"?"Welcome back":"Create your account"}</h2>
        <form onSubmit={authenticate}>
          {authMode==="register" && <input placeholder="Full name" value={name} onChange={e=>setName(e.target.value)} required/>}
          <input type="email" placeholder="Email address" value={email} onChange={e=>setEmail(e.target.value)} required/>
          <input type="password" placeholder="Password (minimum 8 characters)" value={password} onChange={e=>setPassword(e.target.value)} minLength={8} required/>
          <button className="primary full" disabled={busy}>{busy?"Please wait...":authMode==="login"?"Sign in":"Create account"}</button>
        </form>
        {error&&<p className="error">{error}</p>}
        <p className="switch" onClick={()=>{setAuthMode(authMode==="login"?"register":"login");setError("");}}>
          {authMode==="login"?"New to NEXUS BI? Create account":"Already registered? Sign in"}
        </p>
      </div>
    </div>
  );

  const chartData=analysis?.chart.labels.map((label,i)=>{
    const row:any={name:label};
    Object.entries(analysis.chart.series).forEach(([key,values])=>row[key]=values[i]);
    return row;
  }) || [];
  const seriesNames=analysis ? Object.keys(analysis.chart.series):[];

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="logo"><div className="brand-mark"><BrainCircuit/></div><div><b>NEXUS BI</b><small>INTELLIGENCE PLATFORM</small></div></div>
        <div className="nav-label">WORKSPACE</div>
        {[
          ["Dashboard",LayoutDashboard],["Data Workspace",Database],
          ["Analytics",ChartNoAxesCombined],["AI Advisor",BrainCircuit],
          ["Forecasting",TrendingUp],["Reports",FileText]
        ].map(([label,Icon]:any)=><button key={label} className={"nav-item "+(page===label?"active":"")} onClick={()=>setPage(label)}><Icon size={18}/>{label}</button>)}
        <div className="sidebar-bottom">
          <div className="user-box"><div className="avatar">{user?.name?.[0]||"N"}</div><div><b>{user?.name||"User"}</b><small>{user?.email}</small></div></div>
          <button className="nav-item" onClick={logout}><LogOut size={18}/>Sign out</button>
        </div>
      </aside>

      <main className="main">
        <header className="topbar"><div><span className="eyebrow">BUSINESS INTELLIGENCE</span><h2>{page}</h2></div><div className="top-right"><span className="status-dot"/> System online <span className="avatar">{user?.name?.[0]||"N"}</span></div></header>
        <div className="content">
          {error&&<div className="error-banner">{error}<button onClick={()=>setError("")}>×</button></div>}

          {page==="Dashboard"&&<>
            <section className="welcome"><div><span className="eyebrow light">YOUR DATA. YOUR DECISIONS.</span><h1>Turn business data<br/>into <span>better decisions.</span></h1><p>Explore your data, discover patterns and make informed decisions with NEXUS BI.</p><button className="white-btn" onClick={()=>setPage("Data Workspace")}><Upload size={17}/> Upload your data</button></div><div className="welcome-icon"><ChartNoAxesCombined size={100}/></div></section>
            <div className="section-heading"><div><h3>Workspace overview</h3><p>Your current analytics snapshot</p></div></div>
            <div className="stats-grid">
              <Stat icon={Rows3} label="Total records" value={analysis?analysis.rows.toLocaleString():"—"}/>
              <Stat icon={Columns3} label="Data columns" value={analysis?analysis.columns:"—"}/>
              <Stat icon={AlertTriangle} label="Missing values" value={analysis?analysis.missing_values:"—"}/>
              <Stat icon={Database} label="Active dataset" value={dataset?"1":"0"}/>
            </div>
            <div className="panel upload-panel"><div className="panel-icon"><Upload/></div><div><h3>Start with your data</h3><p>Upload a CSV or Excel file to generate analytics and insights.</p></div><button className="primary" onClick={()=>setPage("Data Workspace")}>Open workspace</button></div>
            <div className="panel"><h3>Platform capabilities</h3><div className="capabilities"><Feature icon={ChartNoAxesCombined} title="Data Analytics" text="Explore numerical summaries and charts."/><Feature icon={Sparkles} title="AI Advisor" text="Ask questions about your uploaded dataset."/><Feature icon={TrendingUp} title="Forecasting" text="Explore simple linear trend estimates."/><Feature icon={FileText} title="Reports" text="Generate downloadable PDF summaries."/></div></div>
          </>}

          {page==="Data Workspace"&&<><div className="section-heading"><div><h3>Dataset manager</h3><p>Upload a CSV or Excel dataset (maximum 20 MB).</p></div></div><label className="dropzone"><Upload size={32}/><h3>Upload your business data</h3><p>Choose a .CSV, .XLSX or .XLS file</p><span className="primary">Browse files</span><input type="file" accept=".csv,.xlsx,.xls" onChange={e=>uploadFile(e.target.files?.[0])}/></label>{busy&&<p className="muted">Processing your dataset...</p>}{filename&&<div className="panel"><h3>Current dataset</h3><p>{filename}</p><p>{analysis?.rows} rows · {analysis?.columns} columns</p><button className="secondary" onClick={refreshAnalysis}><RefreshCw size={16}/> Refresh analysis</button></div>}</>}

          {page==="Analytics"&&<><div className="section-heading"><div><h3>Data analytics</h3><p>{filename||"Upload a dataset to begin."}</p></div><button className="secondary" onClick={refreshAnalysis}><RefreshCw size={16}/> Refresh</button></div>{analysis?<><div className="stats-grid"><Stat icon={Rows3} label="Rows" value={analysis.rows.toLocaleString()}/><Stat icon={Columns3} label="Columns" value={analysis.columns}/><Stat icon={AlertTriangle} label="Missing values" value={analysis.missing_values}/><Stat icon={Database} label="Duplicate rows" value={analysis.duplicate_rows}/></div><div className="panel"><h3>Data trends</h3><p className="muted">First 30 records · Numeric columns</p>{seriesNames.length?<ResponsiveContainer width="100%" height={310}><LineChart data={chartData}><CartesianGrid strokeDasharray="3 3"/><XAxis dataKey="name"/><YAxis/><Tooltip/><Line type="monotone" dataKey={seriesNames[0]} stroke="#7966f5" strokeWidth={3}/></LineChart></ResponsiveContainer>:<p>No numeric columns available for charting.</p>}</div><div className="panel"><h3>Column statistics</h3><div className="table-wrap"><table><thead><tr><th>Column</th><th>Mean</th><th>Minimum</th><th>Maximum</th><th>Total</th></tr></thead><tbody>{Object.entries(analysis.statistics).map(([col,s])=><tr key={col}><td>{col}</td><td>{s.mean}</td><td>{s.min}</td><td>{s.max}</td><td>{s.sum}</td></tr>)}</tbody></table></div></div><div className="panel"><h3>Data preview</h3><div className="table-wrap"><table><thead><tr>{analysis.column_names.map(c=><th key={c}>{c}</th>)}</tr></thead><tbody>{analysis.preview.map((row,i)=><tr key={i}>{analysis.column_names.map(c=><td key={c}>{row[c]}</td>)}</tr>)}</tbody></table></div></div></>:<Empty onClick={()=>setPage("Data Workspace")}/>}</>}

          {page==="AI Advisor"&&<><div className="section-heading"><div><h3><Sparkles size={19}/> AI Business Advisor</h3><p>Ask questions about your uploaded data.</p></div></div><div className="panel advisor"><div className="advisor-icon"><BrainCircuit size={34}/></div><h3>What would you like to understand?</h3><p className="muted">Ask about patterns, totals, missing data or business trends.</p><form onSubmit={askAI}><textarea value={question} onChange={e=>setQuestion(e.target.value)} placeholder="Example: Summarize my dataset and identify important trends..." required/><button className="primary" disabled={busy||!dataset}><Send size={16}/> {busy?"Analyzing...":"Ask NEXUS AI"}</button></form>{answer&&<div className="answer"><b>Analysis response</b><p>{answer}</p></div>}{!dataset&&<p className="muted">Upload a dataset first to use the advisor.</p>}</div></>}

          {page==="Forecasting"&&<><div className="section-heading"><div><h3>Trend forecasting</h3><p>Generate a basic linear trend estimate from your first numeric column.</p></div><button className="primary" onClick={getForecast} disabled={!dataset||busy}>Generate forecast</button></div>{forecast&&<div className="panel"><h3>Forecast: {forecast.column}</h3><p className="muted">{forecast.method}</p><ResponsiveContainer width="100%" height={300}><BarChart data={forecast.forecast.map((v:number,i:number)=>({period:"Future "+(i+1),value:v}))}><CartesianGrid strokeDasharray="3 3"/><XAxis dataKey="period"/><YAxis/><Tooltip/><Bar dataKey="value" fill="#7966f5"/></BarChart></ResponsiveContainer><p className="muted">{forecast.note}</p></div>}{!dataset&&<Empty onClick={()=>setPage("Data Workspace")}/>}</>}

          {page==="Reports"&&<><div className="section-heading"><div><h3>Reports centre</h3><p>Export a PDF summary of your uploaded dataset.</p></div></div><div className="panel report-card"><FileText size={42}/><h3>NEXUS BI Data Report</h3><p>Includes dataset dimensions, missing values, duplicates and numeric column summaries.</p><button className="primary" onClick={downloadReport} disabled={!dataset}><FileText size={17}/> Download PDF report</button>{!dataset&&<p className="muted">Upload a dataset to enable reports.</p>}</div></>}
        </div>
      </main>
    </div>
  );
}

function Stat({icon:Icon,label,value}:any){return <div className="stat-card"><div className="stat-icon"><Icon size={20}/></div><p>{label}</p><strong>{value}</strong></div>}
function Feature({icon:Icon,title,text}:any){return <div className="feature"><Icon size={23}/><div><b>{title}</b><p>{text}</p></div></div>}
function Empty({onClick}:any){return <div className="panel empty"><Database size={35}/><h3>No dataset loaded</h3><p>Upload a file to unlock this workspace.</p><button className="primary" onClick={onClick}>Upload dataset</button></div>}
