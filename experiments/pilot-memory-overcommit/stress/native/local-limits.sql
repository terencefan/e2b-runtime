-- Only the isolated localhost:15432 experiment database is used.
INSERT INTO project_limits (
 team_id,max_length_hours,concurrent_sandboxes,concurrent_template_builds,
 max_vcpu,max_ram_mb,disk_mb,events_ttl_days,default_free_disk_size_mb,
 max_disk_size_mb,max_free_disk_size_mb,api_team_rps_list,api_team_rps_delete,max_secrets
)
SELECT '0b8a3ded-4489-4722-afd1-1d82e64ec2d5',8,512,10,
 max_vcpu,max_ram_mb,disk_mb,events_ttl_days,default_free_disk_size_mb,
 max_disk_size_mb,max_free_disk_size_mb,api_team_rps_list,api_team_rps_delete,max_secrets
FROM default_limits
ON CONFLICT (team_id) DO UPDATE SET concurrent_sandboxes=512,max_length_hours=8;
