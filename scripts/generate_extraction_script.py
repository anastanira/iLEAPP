"""
Generates extraction scripts for collecting iOS artifact data directly from an iPhone.

This module creates shell scripts that can be run on a jailbroken iPhone (via SSH)
or used with tools like libimobiledevice to extract forensic artifacts without 
needing a Mac computer.

Supported output formats:
- shell: A bash script that can be run on a jailbroken iPhone via SSH
- tar: A tar command to create an archive of all artifacts
- filelist: A list of files/directories for use with scp, rsync, or other tools
"""

import os
import pathlib


def convert_glob_to_find_pattern(glob_pattern):
    """
    Convert an iLEAPP glob pattern to a find command pattern.
    
    iLEAPP uses patterns like:
    - */path/to/file* 
    - **/file.db*
    - **/*-journal
    
    Args:
        glob_pattern: An iLEAPP artifact path pattern
        
    Returns:
        A tuple of (find_path, find_name_pattern) or None if not convertible
    """
    pattern = glob_pattern.strip()
    
    # Handle patterns that start with ** (match anywhere)
    if pattern.startswith('**/'):
        # This means search from root for anything matching the rest
        name_pattern = pattern[3:]  # Remove **/
        return ('/', name_pattern)
    
    # Handle patterns that start with * (typically */path/...)
    if pattern.startswith('*/'):
        # This typically means search from common iOS root paths
        remaining = pattern[2:]  # Remove */
        return ('/', remaining)
    
    # Handle patterns starting with **mobile or similar
    if pattern.startswith('**'):
        remaining = pattern[2:]
        return ('/', remaining)
    
    return ('/', pattern)


def generate_find_commands(path_patterns):
    """
    Generate find commands from a list of iLEAPP path patterns.
    
    Args:
        path_patterns: List of iLEAPP artifact path patterns
        
    Returns:
        List of find command strings
    """
    commands = []
    seen_patterns = set()
    
    for pattern in path_patterns:
        if pattern in seen_patterns:
            continue
        seen_patterns.add(pattern)
        
        # Skip patterns that are too generic
        if pattern in ('*', '**', '*.*', '**/*'):
            continue
            
        result = convert_glob_to_find_pattern(pattern)
        if result:
            search_path, name_pattern = result
            # Escape special characters for shell
            escaped_pattern = name_pattern.replace("'", "'\\''")
            commands.append(f"find /private/var {search_path} -path '*{escaped_pattern}' -type f 2>/dev/null")
    
    return commands


def generate_shell_script(path_patterns, output_dir="/tmp/ileapp_extract"):
    """
    Generate a shell script that can run on a jailbroken iPhone to extract artifacts.
    
    Args:
        path_patterns: List of iLEAPP artifact path patterns
        output_dir: Directory on iPhone where extracted files will be copied
        
    Returns:
        Shell script as a string
    """
    script_lines = [
        "#!/bin/bash",
        "#",
        "# iLEAPP iOS Artifact Extraction Script",
        "# ",
        "# This script extracts iOS forensic artifacts from a jailbroken iPhone.",
        "# Run this script on the iPhone via SSH or a terminal app.",
        "#",
        "# Usage:",
        "#   chmod +x extract_artifacts.sh",
        "#   ./extract_artifacts.sh",
        "#",
        "# The extracted files will be placed in the output directory,",
        "# maintaining the original directory structure.",
        "#",
        "",
        "set -e",
        "",
        f'OUTPUT_DIR="{output_dir}"',
        "",
        '# Create output directory',
        'mkdir -p "$OUTPUT_DIR"',
        "",
        '# Log file',
        'LOG_FILE="$OUTPUT_DIR/extraction.log"',
        'echo "iLEAPP Artifact Extraction - $(date)" > "$LOG_FILE"',
        'echo "Output directory: $OUTPUT_DIR" >> "$LOG_FILE"',
        'echo "" >> "$LOG_FILE"',
        "",
        '# Function to copy file preserving directory structure',
        'copy_file() {',
        '    local src="$1"',
        '    if [ -f "$src" ]; then',
        '        # Get the directory path relative to root',
        '        local rel_path="${src#/}"',
        '        local dest_dir="$OUTPUT_DIR/$(dirname "$rel_path")"',
        '        mkdir -p "$dest_dir"',
        '        cp -p "$src" "$dest_dir/" 2>/dev/null && echo "Copied: $src" >> "$LOG_FILE" || echo "Failed: $src" >> "$LOG_FILE"',
        '    fi',
        '}',
        "",
        '# Counter for progress',
        'TOTAL_COPIED=0',
        "",
        'echo "Starting artifact extraction..."',
        'echo ""',
        "",
    ]
    
    # Group patterns by common base paths for efficiency
    ios_base_paths = [
        "/private/var",
        "/var",
        "/private/var/mobile",
        "/private/var/root",
        "/private/var/containers",
        "/private/var/wireless",
    ]
    
    # Add search commands for each pattern
    script_lines.append("# Search and copy artifact files")
    script_lines.append("echo 'Searching for artifact files...'")
    script_lines.append("")
    
    seen_patterns = set()
    for pattern in sorted(set(path_patterns)):
        if pattern in seen_patterns:
            continue
        seen_patterns.add(pattern)
        
        # Skip patterns that are too generic
        if pattern in ('*', '**', '*.*', '**/*'):
            continue
        
        # Convert glob pattern to find-compatible pattern
        clean_pattern = pattern.strip()
        
        # Handle patterns starting with * or **
        if clean_pattern.startswith('**/'):
            search_pattern = clean_pattern[3:]
        elif clean_pattern.startswith('*/'):
            search_pattern = clean_pattern[2:]
        elif clean_pattern.startswith('**'):
            search_pattern = clean_pattern[2:]
        else:
            search_pattern = clean_pattern
        
        # Escape single quotes for shell
        escaped_pattern = search_pattern.replace("'", "'\\''")
        
        # Create find command with multiple base paths
        script_lines.append(f"# Pattern: {pattern}")
        script_lines.append(f"for f in $(find /private/var -path '*{escaped_pattern}' -type f 2>/dev/null); do")
        script_lines.append("    copy_file \"$f\"")
        script_lines.append("    TOTAL_COPIED=$((TOTAL_COPIED + 1))")
        script_lines.append("done")
        script_lines.append("")
    
    # Add summary and completion
    script_lines.extend([
        'echo ""',
        'echo "Extraction complete!"',
        'echo "Total files copied: $TOTAL_COPIED"',
        'echo "Output directory: $OUTPUT_DIR"',
        'echo ""',
        'echo "Summary:" >> "$LOG_FILE"',
        'echo "Total files copied: $TOTAL_COPIED" >> "$LOG_FILE"',
        'echo "Completed at: $(date)" >> "$LOG_FILE"',
        "",
        '# Create a tar archive for easy transfer',
        'echo "Creating tar archive..."',
        f'tar -czf "{output_dir}.tar.gz" -C "$(dirname $OUTPUT_DIR)" "$(basename $OUTPUT_DIR)"',
        f'echo "Archive created: {output_dir}.tar.gz"',
        'echo ""',
        'echo "You can now transfer the archive to your analysis machine using:"',
        f'echo "  scp root@<iphone-ip>:{output_dir}.tar.gz ."',
    ])
    
    return "\n".join(script_lines)


def generate_tar_command(path_patterns, output_file="/tmp/ileapp_extract.tar.gz"):
    """
    Generate a tar command that creates an archive of all artifact files.
    
    This is useful for quick extraction when you have SSH access.
    
    Args:
        path_patterns: List of iLEAPP artifact path patterns
        output_file: Path for the output tar.gz file
        
    Returns:
        Tar command as a string
    """
    lines = [
        "#!/bin/bash",
        "#",
        "# iLEAPP iOS Artifact Tar Archive Script",
        "#",
        "# This script creates a tar archive of iOS forensic artifacts.",
        "# Run on a jailbroken iPhone via SSH.",
        "#",
        "",
        f'OUTPUT_FILE="{output_file}"',
        'TEMP_LIST="/tmp/ileapp_files.txt"',
        "",
        '# Clear previous file list',
        '> "$TEMP_LIST"',
        "",
        'echo "Finding artifact files..."',
        "",
    ]
    
    seen_patterns = set()
    for pattern in sorted(set(path_patterns)):
        if pattern in seen_patterns:
            continue
        seen_patterns.add(pattern)
        
        if pattern in ('*', '**', '*.*', '**/*'):
            continue
        
        clean_pattern = pattern.strip()
        
        if clean_pattern.startswith('**/'):
            search_pattern = clean_pattern[3:]
        elif clean_pattern.startswith('*/'):
            search_pattern = clean_pattern[2:]
        elif clean_pattern.startswith('**'):
            search_pattern = clean_pattern[2:]
        else:
            search_pattern = clean_pattern
        
        escaped_pattern = search_pattern.replace("'", "'\\''")
        lines.append(f"find /private/var -path '*{escaped_pattern}' -type f 2>/dev/null >> \"$TEMP_LIST\"")
    
    lines.extend([
        "",
        '# Remove duplicates and create archive',
        'sort -u "$TEMP_LIST" > "${TEMP_LIST}.sorted"',
        'mv "${TEMP_LIST}.sorted" "$TEMP_LIST"',
        "",
        'FILE_COUNT=$(wc -l < "$TEMP_LIST")',
        'echo "Found $FILE_COUNT files to archive"',
        'echo ""',
        "",
        'if [ "$FILE_COUNT" -gt 0 ]; then',
        '    echo "Creating tar archive..."',
        '    tar -czf "$OUTPUT_FILE" -T "$TEMP_LIST" 2>/dev/null',
        '    echo "Archive created: $OUTPUT_FILE"',
        '    echo "Size: $(du -h "$OUTPUT_FILE" | cut -f1)"',
        'else',
        '    echo "No files found to archive"',
        'fi',
        "",
        '# Cleanup',
        'rm -f "$TEMP_LIST"',
        "",
        'echo ""',
        'echo "Transfer the archive using:"',
        f'echo "  scp root@<iphone-ip>:{output_file} ."',
    ])
    
    return "\n".join(lines)


def generate_file_list(path_patterns):
    """
    Generate a file list format suitable for use with rsync, scp, or similar tools.
    
    This creates a list of patterns that can be used with rsync --include-from
    or similar tools.
    
    Args:
        path_patterns: List of iLEAPP artifact path patterns
        
    Returns:
        File list content as a string
    """
    lines = [
        "# iLEAPP iOS Artifact File Patterns",
        "#",
        "# This file contains patterns for iOS forensic artifacts.",
        "# Use with rsync, scp, or similar tools.",
        "#",
        "# Example rsync usage:",
        "#   rsync -avz --include-from=this_file.txt root@iphone:/private/var/ ./extracted/",
        "#",
        "# Example with find and tar over SSH:",
        "#   ssh root@iphone 'cd /private/var && find . -name \"pattern\" -type f' | tar -czvf backup.tar.gz -T -",
        "#",
        "",
    ]
    
    seen_patterns = set()
    for pattern in sorted(set(path_patterns)):
        if pattern in seen_patterns:
            continue
        seen_patterns.add(pattern)
        
        if pattern in ('*', '**', '*.*', '**/*'):
            continue
        
        lines.append(pattern)
    
    return "\n".join(lines)


def generate_libimobiledevice_script(path_patterns, output_dir="./ileapp_extract"):
    """
    Generate a script that uses libimobiledevice (idevicebackup2, ifuse) to extract files.
    
    This is for non-jailbroken iPhones or when using libimobiledevice from a Linux/Windows machine.
    
    Args:
        path_patterns: List of iLEAPP artifact path patterns
        output_dir: Local directory where files will be extracted
        
    Returns:
        Shell script as a string
    """
    lines = [
        "#!/bin/bash",
        "#",
        "# iLEAPP iOS Artifact Extraction via libimobiledevice",
        "#",
        "# This script uses libimobiledevice tools to extract iOS forensic artifacts",
        "# from an iPhone connected via USB. No jailbreak required for backup method.",
        "#",
        "# Prerequisites:",
        "#   - libimobiledevice installed (apt install libimobiledevice-utils on Ubuntu/Debian)",
        "#   - iPhone connected via USB and trusted",
        "#   - For full filesystem access, iPhone must be jailbroken and have AFC2 installed",
        "#",
        "# Methods:",
        "#   1. iTunes backup method (--backup): Works with any iPhone, extracts available data",
        "#   2. AFC mount method (--mount): Requires jailbroken iPhone with AFC2",
        "#",
        "",
        "set -e",
        "",
        f'OUTPUT_DIR="{output_dir}"',
        'BACKUP_DIR="$OUTPUT_DIR/backup"',
        'MOUNT_DIR="$OUTPUT_DIR/mount"',
        "",
        '# Parse command line arguments',
        'METHOD="backup"',
        'while [[ $# -gt 0 ]]; do',
        '    case $1 in',
        '        --backup)',
        '            METHOD="backup"',
        '            shift',
        '            ;;',
        '        --mount)',
        '            METHOD="mount"', 
        '            shift',
        '            ;;',
        '        --help)',
        '            echo "Usage: $0 [--backup|--mount]"',
        '            echo ""',
        '            echo "Options:"',
        '            echo "  --backup  Create iTunes backup and extract artifacts (default, works on all iPhones)"',
        '            echo "  --mount   Mount filesystem via AFC2 and copy files (requires jailbreak + AFC2)"',
        '            exit 0',
        '            ;;',
        '        *)',
        '            echo "Unknown option: $1"',
        '            exit 1',
        '            ;;',
        '    esac',
        'done',
        "",
        '# Check for required tools',
        'check_command() {',
        '    if ! command -v "$1" &> /dev/null; then',
        '        echo "Error: $1 is not installed"',
        '        echo "Install libimobiledevice: apt install libimobiledevice-utils"',
        '        exit 1',
        '    fi',
        '}',
        "",
        '# Check for connected device',
        'check_device() {',
        '    if ! idevice_id -l | grep -q .; then',
        '        echo "Error: No iPhone detected. Make sure device is connected and trusted."',
        '        exit 1',
        '    fi',
        '    UDID=$(idevice_id -l | head -1)',
        '    echo "Found device: $UDID"',
        '}',
        "",
        'mkdir -p "$OUTPUT_DIR"',
        "",
        'if [ "$METHOD" = "backup" ]; then',
        '    echo "=== iTunes Backup Method ==="',
        '    check_command idevicebackup2',
        '    check_device',
        '    echo ""',
        '    echo "Creating backup... This may take a while."',
        '    mkdir -p "$BACKUP_DIR"',
        '    idevicebackup2 backup --full "$BACKUP_DIR"',
        '    echo ""',
        '    echo "Backup complete!"',
        '    echo "Output directory: $BACKUP_DIR"',
        '    echo ""',
        '    echo "You can now analyze this backup with iLEAPP using:"',
        '    echo "  python ileapp.py -t itunes -i \\"$BACKUP_DIR/$UDID\\" -o ./output"',
        'else',
        '    echo "=== AFC Mount Method (requires jailbreak + AFC2) ==="',
        '    check_command ifuse',
        '    check_device',
        '    echo ""',
        '    mkdir -p "$MOUNT_DIR"',
        '    echo "Mounting filesystem..."',
        '    ifuse --root "$MOUNT_DIR" || {',
        '        echo "Error: Could not mount root filesystem."',
        '        echo "This method requires a jailbroken iPhone with AFC2 installed."',
        '        exit 1',
        '    }',
        '    echo "Filesystem mounted at $MOUNT_DIR"',
        '    echo ""',
        '    echo "Copying artifact files..."',
        '',
    ]
    
    # Add copy commands for AFC mount method
    seen_patterns = set()
    for pattern in sorted(set(path_patterns)):
        if pattern in seen_patterns:
            continue
        seen_patterns.add(pattern)
        
        if pattern in ('*', '**', '*.*', '**/*'):
            continue
        
        clean_pattern = pattern.strip()
        
        if clean_pattern.startswith('**/'):
            search_pattern = clean_pattern[3:]
        elif clean_pattern.startswith('*/'):
            search_pattern = clean_pattern[2:]
        elif clean_pattern.startswith('**'):
            search_pattern = clean_pattern[2:]
        else:
            search_pattern = clean_pattern
        
        escaped_pattern = search_pattern.replace("'", "'\\''")
        lines.append(f"    find \"$MOUNT_DIR\" -path '*{escaped_pattern}' -type f -exec cp --parents {{}} \"$OUTPUT_DIR/extracted/\" \\; 2>/dev/null || true")
    
    lines.extend([
        '',
        '    echo ""',
        '    echo "Unmounting filesystem..."',
        '    fusermount -u "$MOUNT_DIR" || umount "$MOUNT_DIR"',
        '    echo "Extraction complete!"',
        '    echo "Output directory: $OUTPUT_DIR/extracted"',
        '    echo ""',
        '    echo "You can now analyze this extraction with iLEAPP using:"',
        '    echo "  python ileapp.py -t fs -i \\"$OUTPUT_DIR/extracted\\" -o ./output"',
        'fi',
    ])
    
    return "\n".join(lines)


def get_all_artifact_paths(loader):
    """
    Get all artifact paths from the plugin loader.
    
    Args:
        loader: A PluginLoader instance
        
    Returns:
        Set of unique path patterns
    """
    path_set = set()
    
    for plugin in loader.plugins:
        if plugin.module_name == 'logarchive':
            continue
        if isinstance(plugin.search, tuple):
            for path in plugin.search:
                path_set.add(path)
        elif isinstance(plugin.search, str):
            path_set.add(plugin.search)
    
    return path_set


def write_extraction_scripts(loader, output_path, formats=None):
    """
    Write extraction scripts to the specified output path.
    
    Args:
        loader: A PluginLoader instance
        output_path: Directory to write scripts to
        formats: List of formats to generate. Options: 'shell', 'tar', 'filelist', 'libimobiledevice'
                 Default is all formats.
    
    Returns:
        Dict mapping format name to output file path
    """
    if formats is None:
        formats = ['shell', 'tar', 'filelist', 'libimobiledevice']
    
    path_patterns = get_all_artifact_paths(loader)
    
    output_dir = pathlib.Path(output_path)
    output_dir.mkdir(parents=True, exist_ok=True)
    
    output_files = {}
    
    if 'shell' in formats:
        script = generate_shell_script(list(path_patterns))
        script_path = output_dir / 'extract_artifacts.sh'
        script_path.write_text(script)
        output_files['shell'] = str(script_path)
        print(f"Generated shell script: {script_path}")
    
    if 'tar' in formats:
        script = generate_tar_command(list(path_patterns))
        script_path = output_dir / 'create_archive.sh'
        script_path.write_text(script)
        output_files['tar'] = str(script_path)
        print(f"Generated tar script: {script_path}")
    
    if 'filelist' in formats:
        content = generate_file_list(list(path_patterns))
        file_path = output_dir / 'artifact_patterns.txt'
        file_path.write_text(content)
        output_files['filelist'] = str(file_path)
        print(f"Generated file list: {file_path}")
    
    if 'libimobiledevice' in formats:
        script = generate_libimobiledevice_script(list(path_patterns))
        script_path = output_dir / 'extract_via_libimobiledevice.sh'
        script_path.write_text(script)
        output_files['libimobiledevice'] = str(script_path)
        print(f"Generated libimobiledevice script: {script_path}")
    
    return output_files
