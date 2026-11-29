# JobHunt

Finding a job shouldn't feel like a full-time job.

Most people spend hours every day scrolling LinkedIn, Indeed, and Naukri, only to find the same reposted jobs from staffing agencies and consultancies that never get back to them.

I built **JobHunt** to automate the boring parts so you can focus on preparing for interviews and actually talking to hiring managers.

It runs quietly as a desktop app on your computer, fetches jobs directly from companies hiring in your city, filters out the spam, and ranks them against your resume so you know exactly which ones are worth applying to.

---

### Why this exists

1. **Direct companies only, no middle-men**  
   Recruitment agencies and staffing body shops waste your time. JobHunt uses AI to weed them out before you even see the job. If it's not a real engineering team or direct-hire company, it gets dropped.

2. **Tailored to your actual resume**  
   Instead of applying to everything blindly, JobHunt reads your uploaded resumes and scores each job based on how well your skills match. It even tells you which keywords or skills you're missing.

3. **No duplicate postings**  
   If a company posts the same opening on LinkedIn, Indeed, and Naukri, you'll only see it once.

4. **100% private and on your device**  
   No cloud servers storing your personal info. Your resumes, applications, and search settings stay strictly on your local machine.

---

### How to use it

1. **Download the app**  
   Grab `JobHunt-Setup.exe` from the **Releases** section on this GitHub page and run the installer.
2. **Add your resumes**  
   Upload up to 4 versions of your resume (for example: Backend, Full-stack, or AI/ML).
3. **Pick your target roles**  
   Set up to 5 job titles you want (like `SDE 1`, `Python Developer`) and your city (like `Bengaluru`).
4. **Add your OpenRouter key**  
   Pop your key into the settings page. Using DeepSeek costs around 1 to 2 cents for an entire day of scoring hundreds of jobs.

---

### Building it yourself (For developers)

If you'd like to inspect the code or build from source:

You'll need Python 3.11+, Node 18+, and Rust.

```powershell
# Run the Python backend
.\.venv\Scripts\Activate.ps1
cd apps/api
python -m uvicorn jobhunt_api.api.app:create_app --factory --port 8000

# Run the desktop frontend in another terminal
cd apps/desktop
npm install
npm run dev

# Build the Windows installer .exe
npx tauri build
```

---

### Contributing & Feedback

If you find a bug, a job board changes its layout, or you have an idea to make this better, feel free to open an issue or submit a pull request!
