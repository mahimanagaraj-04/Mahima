document.addEventListener("DOMContentLoaded",()=>{
 const ed=document.querySelector("#codeEditor"),out=document.querySelector("#codeOutput"),run=document.querySelector("#runCode"),reset=document.querySelector("#resetCode"),clear=document.querySelector("#clearCode");
 if(!ed)return; const starter=`<style>body{font-family:Arial;text-align:center;padding:40px;background:#eef1ff}h1{color:#5b5bd6}</style><h1>Hello Study Hub! 🚀</h1><p>Welcome to interactive learning.</p>`;
 ed.value=starter; const execute=()=>{out.innerHTML=ed.value;toast("Code executed successfully!")};
 run?.addEventListener("click",execute);reset?.addEventListener("click",()=>{ed.value=starter;execute()});clear?.addEventListener("click",()=>out.innerHTML="");execute();
});
