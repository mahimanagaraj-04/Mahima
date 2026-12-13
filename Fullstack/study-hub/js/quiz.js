const quizQuestions=[
["What does HTML stand for?",["Hyper Text Markup Language","High Text Machine Language","Hyperlink Text Management Language","Home Tool Markup Language"],0],
["Which CSS property changes text color?",["font-style","color","background","text-size"],1],
["Which keyword declares a JavaScript constant?",["let","var","const","static"],2],
["Which Python symbol starts a comment?",["//","#","<!--","**"],1],
["Which SQL command retrieves data?",["GET","SELECT","FETCHROW","READ"],1],
["Which HTML tag creates a hyperlink?",["<link>","<a>","<href>","<url>"],1],
["Which method selects an element by ID in JavaScript?",["querySelectorId","getElementById","selectId","findId"],1],
["Which Python type stores true/false?",["str","int","bool","list"],2],
["Which CSS layout is one-dimensional?",["Grid","Flexbox","Float","Table"],1],
["What does DOM mean?",["Document Object Model","Data Object Method","Digital Output Mode","Document Order Map"],0]
];
let qi=0,answers=Array(10).fill(null);
function renderQuiz(){const q=quizQuestions[qi];$("#qNumber").textContent=`Question ${qi+1} of 10`;$("#qText").textContent=q[0];$("#quizProgress").style.width=`${((qi+1)/10)*100}%`;$("#options").innerHTML=q[1].map((o,i)=>`<button class="option ${answers[qi]===i?"selected":""}" data-i="${i}">${String.fromCharCode(65+i)}. ${o}</button>`).join("");$$(".option").forEach(b=>b.onclick=()=>{answers[qi]=+b.dataset.i;renderQuiz()});$("#prevQ").disabled=qi===0;$("#nextQ").textContent=qi===9?"Finish Quiz":"Next →"}
function finishQuiz(){const score=answers.reduce((s,a,i)=>s+(a===quizQuestions[i][2]?1:0),0);localStorage.setItem("studyhub-last-score",score);$("#quizBox").innerHTML=`<div class="section-head"><div class="card-icon">🎉</div><h2>Quiz Completed!</h2><p>Your Score: <strong>${score} / 10</strong></p><p>${score>=7?"Congratulations! You passed the quiz.":"Keep practicing and try again!"}</p><button class="btn btn-primary" id="retryQuiz">Retry Quiz</button></div>`;$("#retryQuiz").onclick=()=>location.reload()}
document.addEventListener("DOMContentLoaded",()=>{if(!$("#quizBox"))return;renderQuiz();$("#nextQ").onclick=()=>{if(answers[qi]===null){toast("Please select an answer.");return}if(qi===9)finishQuiz();else{qi++;renderQuiz()}};$("#prevQ").onclick=()=>{if(qi>0){qi--;renderQuiz()}}});
