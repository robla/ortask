# Bash completion for ortask.py/projmgr.py, the common "ort"/"pmgr" aliases, and
# the "cdproj" shell function from misc/cdproj.func.sh.
#
# Source-tree usage:
#   source /path/to/ortask/misc/ortask.completion.sh
#
# Debian packages can install this to:
#   /usr/share/bash-completion/completions/ortask.py
#
# Set ORTASK_PROJMGR if projmgr.py is not on PATH, the same variable
# misc/cdproj.func.sh uses.

# Use the CLI's own task-file discovery and Org parsing.
_ortask_task_ids()
{
    local executable="$1" prefix="$2"
    shift 2
    case "$executable" in
        ort|orti)
            local alias_target="${BASH_ALIASES[$executable]:-}"
            if [[ "$alias_target" == /* && -x "$alias_target" ]]; then
                executable="$alias_target"
            else
                executable=ortask.py
            fi
            ;;
    esac
    python3 -c '
import json
import os
import shlex
import subprocess
import sys
from collections import Counter

executable, prefix, *options = sys.argv[1:]
try:
    if options:
        path = options[0].removeprefix("--file=")
        # COMP_WORDS can retain shell quotes and escapes. Decode one word
        # without evaluating substitutions or splitting literal spaces.
        lexer = shlex.shlex(path, posix=True)
        lexer.whitespace = lexer.commenters = ""
        lexer.whitespace_split = True
        filename = next(lexer, "")
        if path.startswith("~"):
            filename = os.path.expanduser(filename)
        options = [f"--file={filename}"]
    result = subprocess.run(
        [executable, *options, "list", "--all", "--json"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True,
    )
    tasks = json.loads(result.stdout)
except (OSError, ValueError, subprocess.CalledProcessError):
    sys.exit(0)

ids = []
pending = list(reversed(tasks))
while pending:
    task = pending.pop()
    if task["id"] is not None:
        ids.append(task["id"])
    pending.extend(reversed(task["subtasks"]))

counts = Counter(ids)
for task_id in ids:
    if counts[task_id] == 1 and task_id.startswith(prefix):
        print(task_id)
' "$executable" "$prefix" "$@" 2>/dev/null
}


_ortask_complete()
{
    local cur prev words cword command
    COMPREPLY=()

    if type _get_comp_words_by_ref >/dev/null 2>&1; then
        _get_comp_words_by_ref -n : cur prev words cword
    else
        cur="${COMP_WORDS[COMP_CWORD]}"
        prev="${COMP_WORDS[COMP_CWORD-1]}"
        words=("${COMP_WORDS[@]}")
        cword=$COMP_CWORD
    fi

    local subcommands="add apply archive comment done help import info init list log open pull push repair roadmap show status"
    local global_opts="-i --interactive --file --help --version"
    local list_opts="--todo --done --all --root-only --items --format --json --file --help"
    local log_opts="--since --until --all --limit --day-start --format --json --file --help"
    local add_opts="--parent --file --help"
    local info_opts="--file --format --json --help"
    local import_opts="--assignee --dry-run --label --state --help"
    local repair_opts="--dry-run --force --file --help"
    local roadmap_opts="--all --format --json --help"
    local pull_opts="--dry-run --ours --theirs --file --help"
    local push_opts="--dry-run --file --help"
    local apply_opts="--template --week --date --dry-run --file --help"
    local id_opts="--file --help"
    local show_opts="--org --file --help"
    local done_opts="--remove-blockers --file --help"

    case "$prev" in
        --template)
            COMPREPLY=( $(compgen -W "weekly" -- "$cur") )
            return 0
            ;;
        --file)
            COMPREPLY=( $(compgen -f -- "$cur") )
            return 0
            ;;
        --items|--parent|--week|--date|--since|--until|--limit|--day-start)
            return 0
            ;;
        --state)
            [[ " ${words[*]} " == *" import "* ]] &&
                COMPREPLY=( $(compgen -W "all closed open" -- "$cur") )
            return 0
            ;;
    esac

    # Find the first non-option word after the executable/alias.
    command=""
    local i file_opts=()
    for ((i = 1; i < cword; i++)); do
        case "${words[i]}" in
            --file)
                ((i++))
                # Bash may retain an equals sign as its own word.
                if [[ "${words[i]}" == "=" ]]; then
                    ((i++))
                fi
                file_opts=("--file=${words[i]}")
                ;;
            --file=*)
                file_opts=("${words[i]}")
                ;;
            --items|--parent|--format|--template|--week|--date|--since|--until|--limit|--day-start)
                ((i++))
                ;;
            --help|--todo|--done|--all|--root-only|--dry-run|--remove-blockers)
                ;;
            -*)
                ;;
            *)
                command="${words[i]}"
                break
                ;;
        esac
    done

    if [[ "$prev" == --format ]]; then
        local formats="plain json org"
        if [[ "$command" == roadmap ]]; then
            formats="plain json"
        fi
        COMPREPLY=( $(compgen -W "$formats" -- "$cur") )
        return 0
    fi

    if [[ -z "$command" ]]; then
        if [[ "$cur" == -* ]]; then
            COMPREPLY=( $(compgen -W "$global_opts" -- "$cur") )
        else
            COMPREPLY=( $(compgen -W "$subcommands $global_opts" -- "$cur") )
        fi
        return 0
    fi

    if [[ "$cur" == -* ]]; then
        case "$command" in
            add)
                COMPREPLY=( $(compgen -W "$add_opts" -- "$cur") )
                ;;
            apply)
                COMPREPLY=( $(compgen -W "$apply_opts" -- "$cur") )
                ;;
            archive|comment|init|open)
                COMPREPLY=( $(compgen -W "$id_opts" -- "$cur") )
                ;;
            done)
                COMPREPLY=( $(compgen -W "$done_opts" -- "$cur") )
                ;;
            import)
                COMPREPLY=( $(compgen -W "$import_opts" -- "$cur") )
                ;;
            info)
                COMPREPLY=( $(compgen -W "$info_opts" -- "$cur") )
                ;;
            list)
                COMPREPLY=( $(compgen -W "$list_opts" -- "$cur") )
                ;;
            log)
                COMPREPLY=( $(compgen -W "$log_opts" -- "$cur") )
                ;;
            pull)
                COMPREPLY=( $(compgen -W "$pull_opts" -- "$cur") )
                ;;
            push)
                COMPREPLY=( $(compgen -W "$push_opts" -- "$cur") )
                ;;
            repair)
                COMPREPLY=( $(compgen -W "$repair_opts" -- "$cur") )
                ;;
            roadmap)
                COMPREPLY=( $(compgen -W "$roadmap_opts" -- "$cur") )
                ;;
            show)
                COMPREPLY=( $(compgen -W "$show_opts" -- "$cur") )
                ;;
            *)
                COMPREPLY=()
                ;;
        esac
    elif [[ "$command" == roadmap ]]; then
        mapfile -t COMPREPLY < <(_ortask_task_ids "${words[0]}" "$cur" "${file_opts[@]}")
    elif [[ "$command" == show || "$command" == comment || "$command" == pull || "$command" == push ]]; then
        local id_index=$((i + 1))
        if [[ "$command" == show && "${words[id_index]}" == --org ]]; then
            ((id_index++))
        fi
        if [[ "${words[id_index]}" == -- ]]; then
            ((id_index++))
        fi
        if ((cword == id_index)); then
            compopt +o default 2>/dev/null || :
            mapfile -t COMPREPLY < <(_ortask_task_ids "${words[0]}" "$cur" "${file_opts[@]}")
        fi
    fi
}

complete -o default -F _ortask_complete ortask.py
complete -o default -F _ortask_complete ./ortask.py
complete -o default -F _ortask_complete ort
complete -o default -F _ortask_complete orti

# Registered project names, for the arguments that take one.
#
# A registry holds more than projects -- its own README, a docs directory -- and
# only the outward-symlink marker rule in ortasklib/manager.py can tell them
# apart, so this asks projmgr.py rather than globbing the registry. "list
# --format names" skips task-file parsing and costs about 150ms.
_projmgr_projects()
{
    local registry=() i
    for ((i = 1; i < ${#COMP_WORDS[@]}; i++)); do
        if [[ "${COMP_WORDS[i]}" == "--registry" ]]; then
            registry=(--registry "${COMP_WORDS[i+1]}")
            break
        fi
    done
    # --registry goes before the subcommand: every subparser that accepts it
    # uses argparse.SUPPRESS so the global option is the one that always works.
    "${ORTASK_PROJMGR:-projmgr.py}" "${registry[@]}" list --format names 2>/dev/null
}


_projmgr_complete()
{
    local cur prev words cword command
    COMPREPLY=()

    if type _get_comp_words_by_ref >/dev/null 2>&1; then
        _get_comp_words_by_ref -n : cur prev words cword
    else
        cur="${COMP_WORDS[COMP_CWORD]}"
        prev="${COMP_WORDS[COMP_CWORD-1]}"
        words=("${COMP_WORDS[@]}")
        cword=$COMP_CWORD
    fi

    # projadd remains a deprecated alias.
    local subcommands="add cdproj help info init list log migrate projadd repair report rm set set-dirs"
    local global_opts="-i --interactive --commit --no-commit --registry --todo-only --help"
    local add_opts="--name --file --registry --force --priority --yes --commit --no-commit --dry-run --help"
    local info_opts="--name --path --file --format --json --registry --help"
    local repair_opts="--registry --dry-run --force --help"
    local init_opts="--registry --force --dry-run --help"
    local list_opts="--verbose --all --format --json --help"
    local log_opts="--since --until --project --limit --day-start --format --json --registry --help"
    local migrate_opts="--registry --dry-run --help"
    local cdproj_opts="--out --registry --help"
    local report_opts="--layout --no-pager --registry --help"
    local rm_opts="--registry --force --dry-run --help"
    local set_opts="--project --priority --registry --dry-run --commit --no-commit --help"
    local set_dirs_opts="--project --stdin --missing --registry --dry-run --help"

    local format_values="plain json org" word
    for word in "${words[@]}"; do
        [[ "$word" == "list" ]] && format_values="plain json names"
    done

    case "$prev" in
        --format)
            COMPREPLY=( $(compgen -W "$format_values" -- "$cur") )
            return 0
            ;;
        --missing)
            COMPREPLY=( $(compgen -W "keep remove" -- "$cur") )
            return 0
            ;;
        --priority)
            COMPREPLY=( $(compgen -W "A B C none" -- "$cur") )
            return 0
            ;;
        --project)
            COMPREPLY=( $(compgen -W "$(_projmgr_projects)" -- "$cur") )
            return 0
            ;;
        --registry|--file|--name|--out)
            COMPREPLY=( $(compgen -f -- "$cur") )
            return 0
            ;;
        --since|--until|--limit|--day-start)
            return 0
            ;;
        --layout)
            COMPREPLY=( $(compgen -W "brief standard" -- "$cur") )
            return 0
            ;;
    esac

    command=""
    local i
    for ((i = 1; i < cword; i++)); do
        case "${words[i]}" in
            --registry|--file|--name|--format|--project|--missing|--priority|--since|--until|--limit|--day-start|--layout)
                ((i++))
                ;;
            -i|--interactive|--todo-only|--help|--all|--force|--dry-run|--stdin|-n|-p|-f)
                ;;
            -*)
                ;;
            *)
                command="${words[i]}"
                break
                ;;
        esac
    done

    if [[ -z "$command" ]]; then
        if [[ "$cur" == -* ]]; then
            COMPREPLY=( $(compgen -W "$global_opts" -- "$cur") )
        else
            COMPREPLY=( $(compgen -W "$subcommands $global_opts" -- "$cur") )
        fi
        return 0
    fi

    if [[ "$cur" == -* ]]; then
        case "$command" in
            add|projadd)
                COMPREPLY=( $(compgen -W "$add_opts" -- "$cur") )
                ;;
            cdproj)
                COMPREPLY=( $(compgen -W "$cdproj_opts" -- "$cur") )
                ;;
            help)
                COMPREPLY=( $(compgen -W "report --registry --help" -- "$cur") )
                ;;
            info)
                COMPREPLY=( $(compgen -W "$info_opts" -- "$cur") )
                ;;
            repair)
                COMPREPLY=( $(compgen -W "$repair_opts" -- "$cur") )
                ;;
            init)
                COMPREPLY=( $(compgen -W "$init_opts" -- "$cur") )
                ;;
            list)
                COMPREPLY=( $(compgen -W "$list_opts" -- "$cur") )
                ;;
            log)
                COMPREPLY=( $(compgen -W "$log_opts" -- "$cur") )
                ;;
            migrate)
                COMPREPLY=( $(compgen -W "$migrate_opts" -- "$cur") )
                ;;
            report)
                COMPREPLY=( $(compgen -W "$report_opts" -- "$cur") )
                ;;
            rm)
                COMPREPLY=( $(compgen -W "$rm_opts" -- "$cur") )
                ;;
            set)
                COMPREPLY=( $(compgen -W "$set_opts" -- "$cur") )
                ;;
            set-dirs)
                COMPREPLY=( $(compgen -W "$set_dirs_opts" -- "$cur") )
                ;;
            *)
                COMPREPLY=()
                ;;
        esac
    else
        case "$command" in
            cdproj|info|rm)
                COMPREPLY=( $(compgen -W "$(_projmgr_projects)" -- "$cur") )
                ;;
            set-dirs)
                COMPREPLY=( $(compgen -d -- "$cur") )
                ;;
            *)
                COMPREPLY=()
                ;;
        esac
    fi
}

complete -o default -F _projmgr_complete projmgr.py
complete -o default -F _projmgr_complete ./projmgr.py
complete -o default -F _projmgr_complete pmgr
complete -o default -F _projmgr_complete ptui


# "cdproj" is a shell function, not an alias: it supplies the subcommand and
# --out itself, so what the user types is only what follows them. It cannot
# reuse _projmgr_complete, which expects to find the subcommand in the words.
_cdproj_complete()
{
    local cur prev
    COMPREPLY=()

    if type _get_comp_words_by_ref >/dev/null 2>&1; then
        _get_comp_words_by_ref -n : cur prev
    else
        cur="${COMP_WORDS[COMP_CWORD]}"
        prev="${COMP_WORDS[COMP_CWORD-1]}"
    fi

    if [[ "$prev" == "--registry" ]]; then
        COMPREPLY=( $(compgen -d -- "$cur") )
        return 0
    fi

    if [[ "$cur" == -* ]]; then
        local options="--registry --help"
        (( COMP_CWORD == 1 )) && options="-s --save $options"
        COMPREPLY=( $(compgen -W "$options" -- "$cur") )
        return 0
    fi

    # Save accepts at most one project and does not expose the load-only
    # --registry option. Once that project is present there is nothing else to
    # complete.
    if [[ "${COMP_WORDS[1]}" == "-s" || "${COMP_WORDS[1]}" == "--save" ]]; then
        if (( COMP_CWORD == 2 )); then
            COMPREPLY=( $(compgen -W "$(_projmgr_projects)" -- "$cur") )
        fi
        return 0
    fi

    COMPREPLY=( $(compgen -W "$(_projmgr_projects)" -- "$cur") )
}

# No "-o default" here: cdproj takes a project name, so falling back to a list
# of files on a typo would only be noise.
complete -F _cdproj_complete cdproj
