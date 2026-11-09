# Claude Code SessionStart hook printing an index of the notes vault
# (~/notes, see its AGENTS.md): one line per open task and kb note, built
# from their frontmatter. Its output becomes session context, so sessions
# can open only the notes relevant to their work.

notes="${NOTES_DIR:-$HOME/notes}"
[ -d "$notes" ] || exit 0

# Prints one index line per note in the given folder, skipping done tasks,
# with a sort key in front: open tasks doing, blocked, then todo, then by
# name. Reads only each file's frontmatter.
index() {
  for file in "$notes/$1"/*.md; do
    if [ -e "$file" ]; then
      awk -v path="$1/${file##*/}" '
        NR == 1 && $0 != "---" { exit }
        NR > 1 && $0 == "---" { exit }
        match($0, /^[a-z]+: */) {
          key = substr($0, 1, index($0, ":") - 1)
          value = substr($0, RLENGTH + 1)
          sub(/ +#.*$/, "", value)
          gsub(/^["'\'']|["'\'']$/, "", value)
          fields[key] = value
        }
        END {
          status = fields["status"]
          if (status == "done") exit
          tags = ""
          n = split("status linear repo", keys, " ")
          for (i = 1; i <= n; i++)
            if (fields[keys[i]] != "")
              tags = tags (tags == "" ? "" : ", ") fields[keys[i]]
          rank = status == "doing" ? 0 : status == "blocked" ? 1 : 2
          description = fields["description"] == "" ? "(no description)" : fields["description"]
          if (tags != "") tags = " [" tags "]"
          printf "%d %s\t- %s%s: %s\n", rank, path, path, tags, description
        }
      ' "$file"
    fi
  done | sort | cut -f2-
}

echo "Notes vault (~/notes): open a note when its line is relevant to the work; conventions in ~/notes/AGENTS.md."
echo
echo "Open tasks"
index tasks
echo
echo "Knowledge"
index kb
