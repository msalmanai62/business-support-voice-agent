#!/bin/bash
# MedMatch Voice Agent Infrastructure Deployment Script
# Usage: ./deploy.sh [dev|prod] [plan|apply|destroy]

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Default values
ENVIRONMENT=${1:-dev}
ACTION=${2:-plan}
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
DEPLOYMENT_DIR="$PROJECT_ROOT/deployment"

# Function to print colored output
print_status() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

print_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Validate inputs
if [[ ! "$ENVIRONMENT" =~ ^(dev|prod)$ ]]; then
    print_error "Invalid environment. Use 'dev' or 'prod'"
    exit 1
fi

if [[ ! "$ACTION" =~ ^(plan|apply|destroy)$ ]]; then
    print_error "Invalid action. Use 'plan', 'apply', or 'destroy'"
    exit 1
fi

print_status "Starting MedMatch Voice Agent deployment..."
print_status "Environment: $ENVIRONMENT"
print_status "Action: $ACTION"

# Check prerequisites
print_status "Checking prerequisites..."

# Check if terraform is installed
if ! command -v terraform &> /dev/null; then
    print_error "Terraform is not installed. Please install Terraform first."
    exit 1
fi

# Check if AWS CLI is installed
if ! command -v aws &> /dev/null; then
    print_error "AWS CLI is not installed. Please install AWS CLI first."
    exit 1
fi

# Check if Python is installed
if ! command -v python3 &> /dev/null; then
    print_error "Python 3 is not installed. Please install Python 3 first."
    exit 1
fi

# Check if pip is installed
if ! command -v pip3 &> /dev/null; then
    print_error "pip3 is not installed. Please install pip3 first."
    exit 1
fi

# Check AWS credentials
print_status "Checking AWS credentials..."
if ! aws sts get-caller-identity &> /dev/null; then
    print_error "AWS credentials not configured. Please run 'aws configure' first."
    exit 1
fi

print_success "Prerequisites check passed"

# Create deployment directory if it doesn't exist
mkdir -p "$DEPLOYMENT_DIR"

# Build Lambda deployment package if not destroying
if [[ "$ACTION" != "destroy" ]]; then
    print_status "Building Lambda deployment package..."
    
    # Create a temporary directory for building the package
    BUILD_DIR=$(mktemp -d)
    
    # Copy the medmatch_voice_agent module
    cp -r "$PROJECT_ROOT/medmatch_voice_agent" "$BUILD_DIR/"
    
    # Install dependencies in the build directory
    print_status "Installing Python dependencies..."
    pip3 install -r "$PROJECT_ROOT/requirements-lambda.txt" -t "$BUILD_DIR" --quiet
    
    # Create the zip file
    LAMBDA_ZIP="$DEPLOYMENT_DIR/medmatch-voice-agent.zip"
    print_status "Creating deployment package: $LAMBDA_ZIP"
    
    cd "$BUILD_DIR"
    zip -r "$LAMBDA_ZIP" . -x "*.pyc" "*/__pycache__/*" "*.git*"
    cd "$SCRIPT_DIR"
    
    # Clean up temporary directory
    rm -rf "$BUILD_DIR"
    
    print_success "Lambda deployment package created: $LAMBDA_ZIP"
fi

# Initialize Terraform
print_status "Initializing Terraform..."
cd "$SCRIPT_DIR"

if [ ! -d ".terraform" ]; then
    terraform init
else
    terraform init -upgrade
fi

# Validate Terraform configuration
print_status "Validating Terraform configuration..."
terraform validate

# Check for required variables
TFVARS_FILE="environments/${ENVIRONMENT}.tfvars"
if [ ! -f "$TFVARS_FILE" ]; then
    print_error "Environment configuration file not found: $TFVARS_FILE"
    exit 1
fi

# Check for local tfvars file with sensitive values
LOCAL_TFVARS="terraform.tfvars.local"
if [ ! -f "$LOCAL_TFVARS" ] && [[ "$ACTION" != "destroy" ]]; then
    print_warning "Local tfvars file not found: $LOCAL_TFVARS"
    print_warning "Please create this file with your sensitive variables:"
    echo ""
    echo "livekit_api_key    = \"your-livekit-api-key\""
    echo "livekit_api_secret = \"your-livekit-api-secret\""
    echo ""
    print_warning "You can also set these via environment variables:"
    echo "export TF_VAR_livekit_api_key=\"your-api-key\""
    echo "export TF_VAR_livekit_api_secret=\"your-api-secret\""
fi

# Set Terraform workspace
WORKSPACE="medmatch-voice-agent-${ENVIRONMENT}"
print_status "Setting Terraform workspace: $WORKSPACE"

if terraform workspace list | grep -q "$WORKSPACE"; then
    terraform workspace select "$WORKSPACE"
else
    terraform workspace new "$WORKSPACE"
fi

# Execute Terraform command
VAR_FILES="-var-file=$TFVARS_FILE"
if [ -f "$LOCAL_TFVARS" ]; then
    VAR_FILES="$VAR_FILES -var-file=$LOCAL_TFVARS"
fi

case $ACTION in
    plan)
        print_status "Running Terraform plan..."
        terraform plan $VAR_FILES -out="$ENVIRONMENT.tfplan"
        print_success "Terraform plan completed. Review the plan above."
        print_status "To apply these changes, run: ./deploy.sh $ENVIRONMENT apply"
        ;;
    apply)
        if [ -f "$ENVIRONMENT.tfplan" ]; then
            print_status "Applying Terraform plan..."
            terraform apply "$ENVIRONMENT.tfplan"
            rm -f "$ENVIRONMENT.tfplan"
        else
            print_status "Running Terraform apply (no plan file found)..."
            terraform apply $VAR_FILES
        fi
        print_success "Infrastructure deployment completed!"
        
        # Display important outputs
        print_status "Infrastructure outputs:"
        terraform output -json | jq -r '.environment_config.value | to_entries[] | "\(.key): \(.value)"'
        ;;
    destroy)
        print_warning "This will destroy all infrastructure for environment: $ENVIRONMENT"
        echo -n "Are you sure you want to continue? (yes/no): "
        read -r confirmation
        
        if [[ "$confirmation" == "yes" ]]; then
            print_status "Destroying infrastructure..."
            terraform destroy $VAR_FILES
            print_success "Infrastructure destroyed successfully."
        else
            print_status "Destruction cancelled."
        fi
        ;;
esac

print_success "Deployment script completed!"
