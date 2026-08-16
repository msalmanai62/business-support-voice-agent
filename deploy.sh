#!/bin/bash

# Deployment script for Voice Agent Docker setup
# This script helps with common deployment tasks

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Functions
print_info() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

print_warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Check if .env exists
check_env() {
    if [ ! -f .env ]; then
        print_warn ".env file not found. Creating from .env.docker.example..."
        cp .env.docker.example .env
        print_warn "Please edit .env with your actual configuration before continuing."
        exit 1
    fi
}

# Start services
start_services() {
    print_info "Starting Docker services..."
    docker compose -f docker-compose.prod.yml up -d
    print_info "Services started successfully!"
}

# Stop services
stop_services() {
    print_info "Stopping Docker services..."
    docker compose -f docker-compose.prod.yml down
    print_info "Services stopped successfully!"
}

# Initialize database
init_database() {
    print_info "Initializing database..."
    docker compose -f docker-compose.prod.yml exec -T fastapi uv run python scripts/init_db.py
    print_info "Database initialized successfully!"
}

# Setup business hours
setup_business_hours() {
    print_info "Setting up default business hours..."
    docker compose -f docker-compose.prod.yml exec -T fastapi uv run python scripts/setup_default_business_hours.py
    print_info "Business hours configured successfully!"
}

# Check service health
check_health() {
    print_info "Checking service health..."
    docker compose -f docker-compose.prod.yml ps
}

# View logs
view_logs() {
    if [ -z "$1" ]; then
        docker compose -f docker-compose.prod.yml logs -f
    else
        docker compose -f docker-compose.prod.yml logs -f "$1"
    fi
}

# Rebuild services
rebuild() {
    print_info "Rebuilding services..."
    docker compose -f docker-compose.prod.yml build --no-cache "$1"
    docker compose -f docker-compose.prod.yml up -d "$1"
    print_info "Rebuild completed!"
}

# Main menu
show_menu() {
    echo ""
    echo "=========================================="
    echo "  Voice Agent Docker Deployment Script"
    echo "=========================================="
    echo ""
    echo "1) Start all services"
    echo "2) Stop all services"
    echo "3) Initialize database"
    echo "4) Setup business hours"
    echo "5) Check service health"
    echo "6) View logs (all services)"
    echo "7) View logs (specific service)"
    echo "8) Rebuild service"
    echo "9) Full deployment (start + init + setup)"
    echo "0) Exit"
    echo ""
    read -p "Select an option: " choice
}

# Full deployment
full_deployment() {
    check_env
    print_info "Starting full deployment..."
    start_services
    sleep 5
    init_database
    setup_business_hours
    check_health
    print_info "Full deployment completed successfully!"
    print_info "Access the web dashboard at http://localhost:8000"
}

# Main script logic
case "${1:-}" in
    start)
        check_env
        start_services
        ;;
    stop)
        stop_services
        ;;
    init-db)
        init_database
        ;;
    setup-hours)
        setup_business_hours
        ;;
    health)
        check_health
        ;;
    logs)
        view_logs "$2"
        ;;
    rebuild)
        rebuild "$2"
        ;;
    deploy)
        full_deployment
        ;;
    *)
        show_menu
        case $choice in
            1)
                check_env
                start_services
                ;;
            2)
                stop_services
                ;;
            3)
                init_database
                ;;
            4)
                setup_business_hours
                ;;
            5)
                check_health
                ;;
            6)
                view_logs
                ;;
            7)
                read -p "Enter service name (fastapi/voice-agent/postgres/redis): " service
                view_logs "$service"
                ;;
            8)
                read -p "Enter service name to rebuild: " service
                rebuild "$service"
                ;;
            9)
                full_deployment
                ;;
            0)
                print_info "Exiting..."
                exit 0
                ;;
            *)
                print_error "Invalid option"
                exit 1
                ;;
        esac
        ;;
esac