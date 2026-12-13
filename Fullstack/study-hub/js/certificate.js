document.addEventListener("DOMContentLoaded",()=>{
 const name=$("#studentName"),course=$("#certificateCourse"),date=$("#completionDate"),id=$("#certificateId");
 if(!name)return; const reg=JSON.parse(localStorage.getItem("studyhub-registration")||"{}");name.textContent=reg.fullName||"Student Name";course.textContent=reg.courseSelection||"Data Analytics";date.textContent=new Date().toLocaleDateString("en-IN",{day:"2-digit",month:"long",year:"numeric"});id.textContent="SH-"+Date.now().toString().slice(-8);
 $("#printCert")?.addEventListener("click",()=>window.print());$("#downloadCert")?.addEventListener("click",()=>{window.print();toast("Print dialog opened — choose Save as PDF to download.")});
});
