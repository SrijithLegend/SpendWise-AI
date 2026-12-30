# Put the app online

The app is one Docker container. These steps use Hugging Face Spaces, but any host that runs a Dockerfile works.

**Decide first: who may see the files?** A public Space shows its files to everyone. That includes the trained model and the
snapshot of 11,728 creators. The snapshot has codes instead of names, but someone who also has the YouNiverse dataset could
match its numbers back to channels. A *protected* Space keeps the files private while the app stays public. Hugging Face may
require a paid plan for protected or Docker Spaces, so check its current prices first.

1. **Prepare a folder** with only what the app needs: `Dockerfile`, `.dockerignore`, `requirements.txt`, `src/`, `config/`,
   `web/`, and the model, snapshot and report files listed in [.dockerignore](../.dockerignore). Never include `.env`.
2. **Add a `README.md`** to that folder that starts with:

   ```yaml
   ---
   title: SpendWise AI
   sdk: docker
   app_port: 7860
   ---
   ```

3. **Create the Space and upload the folder.** Use `--public` instead of `--protected` if you accept the point above.

   ```bash
   hf repos create YOUR-NAME/spendwise-ai --type space --space-sdk docker --protected
   hf upload YOUR-NAME/spendwise-ai path/to/folder . --type space
   ```

4. **Add the AI key.** In the Space, open Settings, then "Variables and secrets", and add a secret called `GEMINI_API_KEY`.
5. **Check it in a private browser window:** make a plan, ask "Why not" about a creator, cut the budget, approve, and reload.

A Space without paid storage forgets saved plans when it restarts. A sleeping Space takes a while to wake, so open it shortly
before a demo.
